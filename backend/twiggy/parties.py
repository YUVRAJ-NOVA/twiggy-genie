"""Friends who order together through one link.

The host owns the cart, pays, and is the only one who can say yes. A friend adds dishes for
themselves, and each dish is checked against the rules of the friend who eats it: a vegetarian can
pay for a friend's chicken, and a friend's peanut allergy counts although it is not their order.

What stays private: a friend sees names, dishes and how far the order is, but never the host's
address, budget, diet or allergies. The host sees what friends chose, but not what they avoid.
Postgres enforces both. See the migration.
"""

import asyncio
import re
import secrets
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.accounts import GUEST_START, Door, NewToken, Person, add_token
from twiggy.carts import Cart, No, Refusal, Refused, open_cart, read_cart
from twiggy.dataset import Allergen, VegType
from twiggy.db import session_scope, user_scope
from twiggy.kitchen import Counter
from twiggy.live import LONGEST, Bell
from twiggy.menu import Item
from twiggy.orders import OrderStatus, progress
from twiggy.safety import Diet, Reason, Rules, is_safe, problems
from twiggy.tables import CartRow, PartyItemRow, PartyRow, PartySeatRow, UserRow

HOURS = 3
MOST_FRIENDS = 12
GUEST_DAYS = 1
CODE = r"^[A-Za-z0-9_-]{16}$"
# Friends look again this often while the food is on its way. Before that, the bell rings.
LOOK_AGAIN = 10


def _name(raw: str) -> str:
    """Letters only. Names are shown to other people, so no links, no tricks and no commands."""
    name = " ".join(re.sub(r"[^\w .'\u2019-]|[\d_]", "", raw).split())[:24].strip()
    if not name:
        raise ValueError("Write your name with letters")
    return name


Name = Annotated[str, AfterValidator(_name)]


class Closed(Exception):
    """This link does not work, or not any more. Nobody learns which."""


class NoSeat(Exception):
    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


class Invitation(BaseModel):
    """What anyone with the link may know before they join."""

    host_name: str
    restaurant: str | None
    city: str
    friends: int


class Someone(BaseModel):
    id: uuid.UUID | None
    """None: the host."""
    name: str
    done: bool
    you: bool


class Plate(BaseModel):
    """One dish that someone chose."""

    who: uuid.UUID | None
    dish_id: str | None
    name: str
    food: str
    quantity: int
    price: int


class Choice(BaseModel):
    """A dish of this restaurant that is safe for this friend."""

    id: str
    food: str
    name: str
    price: int
    minutes: int
    spice: int
    rating: float
    veg_type: VegType
    allergens: list[Allergen]
    good_for_all: bool
    """Safe for everyone who has joined so far. Good for sharing."""


class NotForYou(BaseModel):
    food: str
    name: str
    allergens: list[Allergen]
    """Empty: it does not fit your diet."""


class OnItsWay(BaseModel):
    status: OrderStatus
    minutes_left: int


class PartyView(BaseModel):
    """The page of a friend."""

    host_name: str
    city: str
    is_open: bool
    busy: bool
    """The host is changing an order that was placed. Nobody can add to that."""
    restaurant: str | None
    people: list[Someone]
    plates: list[Plate]
    menu: list[Choice]
    not_for_you: list[NotForYou]
    order: OnItsWay | None


# ---------- the host ----------


async def open_party(engine: AsyncEngine, counter: Counter, host: Person, name: str) -> Cart:
    """Makes the link, or gives back the one that already works."""
    async with user_scope(engine, host.id) as session:
        await open_cart(session, host)
        now = func.now()
        open_now = (PartyRow.host_id == host.id, PartyRow.closed_at.is_(None))
        await session.execute(
            update(PartyRow).where(*open_now, PartyRow.expires_at <= now).values(closed_at=now)
        )
        city = await session.scalar(select(UserRow.city).where(UserRow.id == host.id))
        if city is None:
            raise Closed
        if not await session.scalar(select(PartyRow.id).where(*open_now)):
            await session.execute(
                insert(PartyRow).values(
                    host_id=host.id,
                    host_name=name,
                    city=city,
                    code=secrets.token_urlsafe(12),
                    expires_at=now + timedelta(hours=HOURS),
                )
            )
    return await read_cart(engine, counter, host)


async def close_party(engine: AsyncEngine, counter: Counter, host: Person) -> Cart:
    """The link stops working. What the friends have chosen stays in the cart."""
    async with user_scope(engine, host.id) as session:
        await session.execute(
            update(PartyRow)
            .where(PartyRow.host_id == host.id, PartyRow.closed_at.is_(None))
            .values(closed_at=func.now())
        )
    return await read_cart(engine, counter, host)


async def take_out(
    engine: AsyncEngine, counter: Counter, host: Person, friend: uuid.UUID, dish_id: str | None
) -> Cart:
    """The host pays, so the host may take out a dish of a friend. Without a dish the friend
    leaves the party, with everything they chose."""
    async with user_scope(engine, host.id) as session:
        await open_cart(session, host)
        mine = [PartyItemRow.host_id == host.id, PartyItemRow.eater_id == friend]
        if dish_id is not None:
            mine.append(PartyItemRow.dish_id == dish_id)
        await session.execute(delete(PartyItemRow).where(*mine))
        if dish_id is None:
            open_now = select(PartyRow.id).where(
                PartyRow.host_id == host.id, PartyRow.closed_at.is_(None)
            )
            await session.execute(
                delete(PartySeatRow).where(
                    PartySeatRow.user_id == friend, PartySeatRow.party_id.in_(open_now)
                )
            )
    return await read_cart(engine, counter, host)


# ---------- the door ----------


async def look_at_invitation(engine: AsyncEngine, counter: Counter, code: str) -> Invitation:
    async with session_scope(engine) as session:
        row = (
            await session.execute(
                select(
                    PartyRow.host_name,
                    PartyRow.city,
                    CartRow.restaurant_id,
                    select(func.count())
                    .where(PartySeatRow.party_id == PartyRow.id)
                    .scalar_subquery()
                    .label("friends"),
                )
                .outerjoin(CartRow, CartRow.user_id == PartyRow.host_id)
                .where(
                    PartyRow.code == code,
                    PartyRow.closed_at.is_(None),
                    PartyRow.expires_at > func.now(),
                )
            )
        ).one_or_none()
    if row is None:
        raise Closed
    return Invitation(
        host_name=row.host_name,
        restaurant=_restaurant_name(counter, row.restaurant_id),
        city=row.city,
        friends=row.friends,
    )


async def new_guest(
    engine: AsyncEngine, code: str, name: str, diet: Diet, allergens: set[Allergen]
) -> str:
    """Someone without an account. They exist for a day and hold a key for this one page."""
    async with session_scope(engine) as session:
        city = await session.scalar(
            select(PartyRow.city).where(
                PartyRow.code == code,
                PartyRow.closed_at.is_(None),
                PartyRow.expires_at > func.now(),
            )
        )
        if city is None:
            raise Closed
        await session.execute(delete(UserRow).where(UserRow.delete_after < func.now()))
        guest = await session.scalar(
            insert(UserRow)
            .values(
                diet=diet,
                allergens=sorted(allergens),
                city=city,
                delete_after=datetime.now(UTC) + timedelta(days=GUEST_DAYS),
            )
            .returning(UserRow.id)
        )
        if guest is None:
            raise RuntimeError("Postgres did not return the new guest")
        key = await add_token(session, guest, NewToken(name=name, days=GUEST_DAYS), GUEST_START)
    await take_seat(engine, Person(guest, Door.GUEST, name), code, name)
    return key.token


async def take_seat(engine: AsyncEngine, friend: Person, code: str, name: str) -> None:
    try:
        async with user_scope(engine, friend.id) as session:
            known = await session.scalar(
                select(UserRow.allergens.is_not(None) & UserRow.diet.is_not(None)).where(
                    UserRow.id == friend.id
                )
            )
            if not known:
                raise NoSeat("unknown")
            await session.scalar(select(func.take_seat(code, name, MOST_FRIENDS)))
    except DBAPIError as problem:
        if getattr(problem.orig, "sqlstate", None) != "TW002":
            raise
        why = next((w for w in ("own", "full") if w in str(problem.orig)), "closed")
        raise (Closed() if why == "closed" else NoSeat(why)) from None


# ---------- a friend ----------


async def _look(session: AsyncSession, code: str) -> dict[str, Any]:
    seen: dict[str, Any] | None = await session.scalar(
        select(func.friends_view(code, type_=postgresql.JSONB))
    )
    if seen is None:
        raise Closed
    return seen


async def read_party(engine: AsyncEngine, counter: Counter, friend: Person, code: str) -> PartyView:
    async with user_scope(engine, friend.id) as session:
        return await _party(session, counter, friend, code)


async def _party(session: AsyncSession, counter: Counter, friend: Person, code: str) -> PartyView:
    seen = await _look(session, code)
    items = [
        (item, counter.menu.by_id[item["dish_id"]])
        for item in seen["items"]
        if item["dish_id"] in counter.menu.by_id
    ]
    plates = [
        Plate(
            who=item["eater_id"],
            dish_id=item["dish_id"],
            name=known.dish.name,
            food=known.food,
            quantity=item["quantity"],
            price=known.dish.price,
        )
        for item, known in items
    ]
    order = None
    if seen["order"]:
        plates = [
            Plate(who=line.pop("eater_id"), dish_id=None, **line) for line in seen["order"]["lines"]
        ]
        order = _on_its_way(seen["order"])
    choices: list[Choice] = []
    blocked: list[NotForYou] = []
    if seen["is_open"] and seen["restaurant_id"]:
        everyone = await _rules_of_all(session, seen["host_id"])
        choices, blocked = _menu(counter, seen, everyone)
    return PartyView(
        host_name=seen["host_name"],
        city=seen["city"],
        is_open=seen["is_open"],
        busy=seen["busy"],
        restaurant=(seen["order"] or {}).get("restaurant")
        or _restaurant_name(counter, seen["restaurant_id"]),
        people=[
            Someone(id=None, name=seen["host_name"], done=False, you=False),
            *(Someone(**seat, you=seat["id"] == str(friend.id)) for seat in seen["seats"]),
        ],
        plates=plates,
        menu=choices,
        not_for_you=blocked,
        order=order,
    )


def _on_its_way(order: dict[str, Any]) -> OnItsWay:
    times = {
        key: order[key] and datetime.fromisoformat(order[key])
        for key in ("kitchen_at", "cancelled_at", "now")
    }
    clock = SimpleNamespace(**{**order, **times})
    _, status, left = progress(clock, clock.now)
    return OnItsWay(status=status, minutes_left=left)


def _restaurant_name(counter: Counter, restaurant_id: str | None) -> str | None:
    found = (r.name for r in counter.menu.dataset.restaurants if r.id == restaurant_id)
    return next(found, None)


async def _rules_of_all(session: AsyncSession, host_id: str) -> list[Rules]:
    rows = await session.execute(text("SELECT * FROM party_rules(:host)"), {"host": host_id})
    return [Rules(Diet(r.diet), frozenset(map(Allergen, r.allergens)), "") for r in rows]


def _menu(
    counter: Counter, seen: dict[str, Any], everyone: list[Rules]
) -> tuple[list[Choice], list[NotForYou]]:
    """Everything of this restaurant, best first. What is not safe is named, but not offered."""
    mine = Rules(Diet(seen["diet"]), frozenset(map(Allergen, seen["allergens"])), seen["city"])
    here = [
        i for i in counter.menu.on_sale(seen["city"]) if i.restaurant.id == seen["restaurant_id"]
    ]
    choices, blocked = [], {}
    for item in sorted(here, key=lambda i: -i.dish.rating):
        dish = item.dish
        if not is_safe(dish, mine.diet, mine.avoid):
            bad = sorted(dish.allergens & mine.avoid)
            blocked[item.food] = NotForYou(food=item.food, name=_food(counter, item), allergens=bad)
            continue
        choices.append(
            Choice(
                id=dish.id,
                food=item.food,
                name=dish.name,
                price=dish.price,
                minutes=dish.prep_minutes,
                spice=dish.spice_level,
                rating=dish.rating,
                veg_type=dish.veg_type,
                allergens=sorted(dish.allergens),
                good_for_all=len(everyone) > 1
                and all(is_safe(dish, r.diet, r.avoid) for r in everyone),
            )
        )
    return choices, list(blocked.values())


def _food(counter: Counter, item: Item) -> str:
    return counter.menu.foods.get(item.food, item.dish.name)


async def choose(
    engine: AsyncEngine, counter: Counter, friend: Person, code: str, dish_id: str, quantity: int
) -> PartyView:
    """Makes this friend's plate hold exactly this many of a dish. 0 takes it off."""
    async with user_scope(engine, friend.id) as session:
        seen = await _look(session, code)
        host_id = uuid.UUID(seen["host_id"])
        # From here on the host's cart is locked, so a bill can never miss this change.
        cart = (
            await session.execute(text("SELECT * FROM touch_party(:host)"), {"host": host_id})
        ).one_or_none()
        if cart is None or cart.busy or (cart.restaurant is None and quantity):
            raise Closed
        plate = [
            PartyItemRow.host_id == host_id,
            PartyItemRow.eater_id == friend.id,
            PartyItemRow.dish_id == dish_id,
        ]
        if quantity == 0:
            await session.execute(delete(PartyItemRow).where(*plate))
        else:
            _check(counter, seen, cart.restaurant, dish_id, quantity)
            await session.execute(
                postgresql.insert(PartyItemRow)
                .values(
                    host_id=host_id,
                    eater_id=friend.id,
                    dish_id=dish_id,
                    restaurant_id=cart.restaurant,
                    quantity=quantity,
                )
                .on_conflict_do_update(
                    index_elements=["host_id", "eater_id", "dish_id"], set_={"quantity": quantity}
                )
            )
        await _set_done(session, friend, done=False)
        return await _party(session, counter, friend, code)


def _check(
    counter: Counter, seen: dict[str, Any], restaurant_id: str, dish_id: str, quantity: int
) -> None:
    """Says why not, in words. If this ever misses something, the trigger in Postgres does not."""
    item = counter.menu.by_id.get(dish_id)
    if item is None or item.restaurant.id != restaurant_id:
        raise Refused(
            Refusal(
                reason=No.OTHER_RESTAURANT,
                detail="This dabba comes from one restaurant. Choose from its menu.",
            )
        )
    rules = Rules(Diet(seen["diet"]), frozenset(map(Allergen, seen["allergens"])), seen["city"])
    if found := problems(item.dish, item.restaurant, rules):
        detail = " ".join(p.detail for p in found)
        raise Refused(Refusal(reason=Reason(found[0].reason), detail=detail, problems=found))
    most = counter.policies.most_of_one_dish
    if quantity > most:
        raise Refused(Refusal(reason=No.TOO_MANY, detail=f"At most {most} of one dish."))


async def _set_done(session: AsyncSession, friend: Person, *, done: bool) -> None:
    """Only at a party that is open. The host sees a tick."""
    await session.execute(
        update(PartySeatRow)
        .where(PartySeatRow.user_id == friend.id, PartySeatRow.done_at.is_not(None) != done)
        .values(done_at=func.now() if done else None)
    )


async def say_done(
    engine: AsyncEngine, counter: Counter, friend: Person, code: str, *, done: bool
) -> PartyView:
    async with user_scope(engine, friend.id) as session:
        await _look(session, code)
        await _set_done(session, friend, done=done)
        return await _party(session, counter, friend, code)


async def party_news(
    engine: AsyncEngine, counter: Counter, friend: Person, code: str, bell: Bell
) -> AsyncIterator[PartyView]:
    """The page of a friend, again at every change."""
    end = time.monotonic() + LONGEST
    async with bell.listen(friend.id) as event:
        while (left := end - time.monotonic()) > 0:
            event.clear()
            await bell.connect()
            try:
                view = await read_party(engine, counter, friend, code)
            except Closed:
                return
            yield view
            riding = view.order and view.order.status not in (
                OrderStatus.DELIVERED,
                OrderStatus.CANCELLED,
            )
            try:
                await asyncio.wait_for(event.wait(), min(left, LOOK_AGAIN) if riding else left)
            except TimeoutError:
                continue
