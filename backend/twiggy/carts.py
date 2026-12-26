"""The cart. Every dish is checked against the saved profile, inside the same transaction.

The caller only says which dish and how many. Diet, allergens, city, price and opening come from
the database, so neither an AI nor a changed browser can lie about them.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from sqlalchemy import (
    ColumnElement,
    delete,
    exists,
    extract,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.accounts import Person
from twiggy.dataset import Allergen, Dish, Restaurant, VegType
from twiggy.db import user_scope
from twiggy.delivery import Point
from twiggy.explore import PlateDish
from twiggy.kitchen import Counter
from twiggy.policies import Policies
from twiggy.safety import Diet, Problem, Reason, Rules, is_looser, problems
from twiggy.tables import (
    CartItemRow,
    CartRow,
    DishRow,
    OrderRow,
    PartyItemRow,
    RestaurantRow,
    UserPlaceRow,
    UserRow,
)


class Eater(BaseModel):
    """A friend who chose this dish."""

    id: uuid.UUID
    name: str


class Line(BaseModel):
    dish_id: str
    eater: Eater | None = None
    """None: the owner of the cart."""
    food: str
    name: str
    quantity: int
    price: int
    minutes: int
    spice: int
    veg_type: VegType
    allergens: list[Allergen]
    added_by: str
    """website, or the name of the AI assistant's key"""
    problems: list[Problem]
    """Not empty: something changed since it was added, and this dish cannot be ordered now."""
    instead: list[PlateDish]
    """Safe dishes to swap it for, only if it has a problem."""


class From(BaseModel):
    id: str
    name: str
    city: str


class OnlyThisOrder(BaseModel):
    """Extra care on top of the profile, for example for a guest."""

    diet: Diet | None
    avoid: list[Allergen]


class Friend(BaseModel):
    id: uuid.UUID
    name: str
    done: bool


class Party(BaseModel):
    """Friends may add dishes to this cart as long as the link works."""

    code: str
    host_name: str
    expires_at: datetime
    friends: list[Friend]


class Changing(BaseModel):
    """This cart is a change of an order that was already placed."""

    order_id: str
    restaurant: From
    """A changed order stays with its restaurant."""
    paid: int
    seconds_left: int
    """Then the kitchen starts with the order as it was, and this change is dropped."""


class Cart(BaseModel):
    version: int
    restaurant: From | None
    lines: list[Line]
    count: int
    total: int
    """Whole rupees, with nothing added. Lines with a problem are not counted."""
    minutes: int | None
    """The slowest dish plus the way, because the kitchen cooks everything at once."""
    budget: int | None
    over_budget_by: int
    only_this_order: OnlyThisOrder
    can_order: bool
    changing: Changing | None
    party: Party | None = None
    more: list[PlateDish]
    """Other good dishes of this restaurant that are safe and still fit the budget."""


class No(StrEnum):
    """Reasons that are not about the dish itself. The rest are in `safety.Reason`."""

    ASK_ALLERGIES_FIRST = "ask_allergies_first"
    OTHER_RESTAURANT = "other_restaurant"
    TOO_MANY = "too_many"
    CHANGING_ORDER = "changing_order"


class Refusal(BaseModel):
    reason: Reason | No
    detail: str
    problems: list[Problem] = []
    restaurant: From | None = None
    """With `other_restaurant`: where the cart is from. Send its id as `leaving` to start over."""
    instead: list[PlateDish] = []


class Refused(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.detail)
        self.refusal = refusal


DISH_ID = r"^D[0-9]{4}$"


class NoSuchDish(Exception):
    pass


# Everything about a restaurant except its description. Postgres would refuse that column here.
_RESTAURANT = [
    getattr(RestaurantRow, name).label(f"restaurant_{name}")
    for name in Restaurant.model_fields
    if name != "description"
]


def _dish(row: DishRow) -> Dish:
    return Dish.model_validate({name: getattr(row, name) for name in Dish.model_fields})


def _restaurant(row: Any) -> Restaurant:
    fields = {c.name.removeprefix("restaurant_"): getattr(row, c.name) for c in _RESTAURANT}
    return Restaurant.model_validate({**fields, "description": ""})


def _from(restaurant: Restaurant) -> From:
    return From(id=restaurant.id, name=restaurant.name, city=restaurant.city)


@dataclass(frozen=True, slots=True)
class Customer:
    """Who the cart is for."""

    rules: Rules
    extra: OnlyThisOrder
    address: str | None
    home: Point | None
    budget: int | None


def _customer(user: UserRow, place: UserPlaceRow | None, cart: CartRow | None) -> Customer | None:
    """None if an important question was never answered. Then nothing may be added."""
    if user.diet is None or user.allergens is None or user.city is None:
        return None
    profile = Rules(Diet(user.diet), frozenset(map(Allergen, user.allergens)), user.city)
    rules = profile
    if cart is not None:
        diet = Diet(cart.diet) if cart.diet else None
        rules = profile.stricter(diet, [Allergen(a) for a in cart.avoid])
    extra = OnlyThisOrder(
        diet=None if rules.diet == profile.diet else rules.diet,
        avoid=sorted(rules.avoid - profile.avoid),
    )
    home = None
    if place is not None and place.lat is not None and place.lng is not None:
        home = Point(place.lat, place.lng)
    return Customer(rules, extra, place.address if place else None, home, user.budget)


# The person with the address in their city, their cart, and the order it changes (if any), all as
# it is at this moment.
_WHO = (
    select(
        UserRow,
        UserPlaceRow,
        CartRow,
        OrderRow,
        extract("epoch", OrderRow.kitchen_at - func.clock_timestamp()).label("seconds_left"),
    )
    .outerjoin(
        UserPlaceRow,
        (UserPlaceRow.user_id == UserRow.id) & (UserPlaceRow.city == UserRow.city),
    )
    .outerjoin(CartRow, CartRow.user_id == UserRow.id)
    .outerjoin(OrderRow, OrderRow.id == CartRow.changing)
    .execution_options(populate_existing=True)
)


def _changing(row: Any) -> Changing | None:
    order: OrderRow | None = row.OrderRow
    if order is None:
        return None
    return Changing(
        order_id=order.id,
        restaurant=From(id=order.restaurant_id, name=order.restaurant_name, city=order.city),
        paid=order.total,
        seconds_left=max(0, int(row.seconds_left)),
    )


def _too_late(row: Any) -> bool:
    """The order that this cart was meant to change is already in the kitchen, or cancelled."""
    order: OrderRow | None = row.OrderRow
    return order is not None and (row.seconds_left <= 0 or order.cancelled_at is not None)


async def read_cart(engine: AsyncEngine, counter: Counter, person: Person) -> Cart:
    async with user_scope(engine, person.id) as session:
        return await _read(session, counter, person)


async def _read(session: AsyncSession, counter: Counter, person: Person) -> Cart:
    return (await look_at_cart(session, counter, person))[1]


async def look_at_cart(
    session: AsyncSession, counter: Counter, person: Person
) -> tuple[Customer | None, Cart]:
    """Checks every line again. The profile, the menu or the opening may have changed since."""
    rows = (
        await session.execute(
            _WHO.add_columns(
                CartItemRow, DishRow, *_RESTAURANT, func.my_party(type_=JSONB).label("party")
            )
            .outerjoin(CartItemRow, CartItemRow.user_id == UserRow.id)
            .outerjoin(DishRow, DishRow.id == CartItemRow.dish_id)
            .outerjoin(RestaurantRow, RestaurantRow.id == CartRow.restaurant_id)
            .where(UserRow.id == person.id)
            .order_by(CartItemRow.added_at)
        )
    ).all()
    first = rows[0]
    saved: CartRow | None = first.CartRow
    customer = _customer(first.UserRow, first.UserPlaceRow, saved)
    together = _Together.model_validate(first.party) if first.party else _Together()
    party = together.party()
    if _too_late(first):
        # Counts as empty. The next change of the cart clears it for real.
        return customer, _cart(counter, customer, saved, None, None, [], party)
    changing = _changing(first)
    if customer is None or (first.CartItemRow is None and not together.items):
        restaurant_of_order = changing.restaurant if changing else None
        return customer, _cart(counter, customer, saved, changing, restaurant_of_order, [], party)
    restaurant = _restaurant(first)
    km = counter.menu.km_from(restaurant, customer.home)
    rows = [row for row in rows if row.CartItemRow is not None]
    in_cart = {row.DishRow.food for row in rows}
    lines = []
    for row in rows:
        dish = _dish(row.DishRow)
        found = problems(dish, restaurant, customer.rules)
        instead = (
            counter.explorer.instead_of(
                dish.id,
                customer.rules,
                restaurant_id=restaurant.id,
                home=customer.home,
                skip=in_cart,
            )
            if found
            else []
        )
        lines.append(
            Line(
                dish_id=dish.id,
                food=row.DishRow.food,
                name=dish.name,
                quantity=row.CartItemRow.quantity,
                price=dish.price,
                minutes=counter.menu.minutes_for(dish.prep_minutes, km),
                spice=dish.spice_level,
                veg_type=dish.veg_type,
                allergens=sorted(dish.allergens),
                added_by=row.CartItemRow.added_by,
                problems=found,
                instead=instead,
            )
        )
    lines += [
        _line_of_a_friend(counter, item, together, restaurant, customer.rules.city, km)
        for item in together.items
    ]
    return customer, _cart(counter, customer, saved, changing, _from(restaurant), lines, party)


class _FriendsRules(Friend):
    """Read by the server to check a dish. Never sent to anyone, not even to the host."""

    here: bool
    diet: Diet | None
    allergens: list[Allergen] | None


class _FriendsDish(BaseModel):
    eater_id: uuid.UUID
    quantity: int
    dish: dict[str, Any]


class _Open(BaseModel):
    code: str
    host_name: str
    expires_at: datetime


class _Together(BaseModel):
    """What my_party() in the database answers."""

    open: _Open | None = None
    friends: list[_FriendsRules] = []
    items: list[_FriendsDish] = []

    def party(self) -> Party | None:
        if self.open is None:
            return None
        here = [Friend(id=f.id, name=f.name, done=f.done) for f in self.friends if f.here]
        return Party(**self.open.model_dump(), friends=here)


def _line_of_a_friend(
    counter: Counter,
    item: _FriendsDish,
    together: _Together,
    restaurant: Restaurant,
    city: str,
    km: float,
) -> Line:
    """Checked against the friend's own rules. The host only learns that there is a problem."""
    friend = next(f for f in together.friends if f.id == item.eater_id)
    dish = Dish.model_validate({name: item.dish[name] for name in Dish.model_fields})
    if friend.diet is None or friend.allergens is None:  # Never answered: nothing is safe.
        rules = Rules(Diet.JAIN, frozenset(Allergen), city)
    else:
        rules = Rules(friend.diet, frozenset(friend.allergens), city)
    found = problems(dish, restaurant, rules)
    if any(p.reason in (Reason.ALLERGEN, Reason.DIET) for p in found):
        # Without the name: an assistant reads this too, and a stranger chose the name.
        detail = f"{dish.name} is no longer safe for the friend who chose it."
        found = [Problem(reason=Reason.DIET, detail=detail)]
    return Line(
        dish_id=dish.id,
        eater=Eater(id=friend.id, name=friend.name),
        food=item.dish["food"],
        name=dish.name,
        quantity=item.quantity,
        price=dish.price,
        minutes=counter.menu.minutes_for(dish.prep_minutes, km),
        spice=dish.spice_level,
        veg_type=dish.veg_type,
        allergens=sorted(dish.allergens),
        added_by=friend.name,
        problems=found,
        instead=[],
    )


def _cart(
    counter: Counter,
    customer: Customer | None,
    saved: CartRow | None,
    changing: Changing | None,
    restaurant: From | None,
    lines: list[Line],
    party: Party | None = None,
) -> Cart:
    good = [line for line in lines if not line.problems]
    total = sum(line.price * line.quantity for line in good)
    budget = customer.budget if customer else None
    left = None if budget is None else budget - total
    more: list[PlateDish] = []
    if customer is not None and restaurant is not None:
        more = counter.explorer.more_from(
            restaurant.id,
            customer.rules,
            skip={line.food for line in lines},
            at_most=left,
            home=customer.home,
        )
    return Cart(
        version=saved.version if saved else 0,
        restaurant=restaurant,
        lines=lines,
        count=sum(line.quantity for line in lines),
        total=total,
        minutes=max((line.minutes for line in good), default=None),
        budget=budget,
        over_budget_by=max(0, -left) if left is not None else 0,
        only_this_order=customer.extra if customer else OnlyThisOrder(diet=None, avoid=[]),
        can_order=bool(lines) and len(good) == len(lines),
        changing=changing,
        party=party,
        more=more,
    )


async def open_cart(session: AsyncSession, person: Person) -> CartRow:
    """Locks the cart, so a phone and an AI assistant change it one after the other.

    If the change is refused, everything is rolled back, the new version too.
    """
    cart = (
        await session.scalars(
            insert(CartRow)
            .values(user_id=person.id)
            .on_conflict_do_update(
                index_elements=["user_id"], set_={"version": CartRow.version + 1}
            )
            .returning(CartRow)
        )
    ).one()
    if cart.changing is not None and not await session.scalar(
        select(OrderRow.id).where(OrderRow.id == cart.changing, still_open())
    ):
        # The kitchen started without this change. What is left must not become a second order.
        await clear_cart(session, person)
        await session.refresh(cart)
    return cart


def still_open() -> ColumnElement[bool]:
    """The kitchen has not started, so the order can still change."""
    return OrderRow.cancelled_at.is_(None) & (OrderRow.kitchen_at > func.clock_timestamp())


def _my_items(person: Person) -> Any:
    return CartItemRow.user_id == person.id


def _friends_items(person: Person) -> Any:
    return PartyItemRow.host_id == person.id


async def put_dish(
    engine: AsyncEngine,
    counter: Counter,
    person: Person,
    dish_id: str,
    quantity: int,
    *,
    instead_of: str | None = None,
    leaving: str | None = None,
) -> Cart:
    """Makes the cart hold exactly this many of a dish. 0 takes it out.

    "Exactly" and not "more": if the answer gets lost and the request is sent again, nothing is
    added twice. `leaving` is the id of the restaurant whose dishes the person agreed to drop.
    """
    async with user_scope(engine, person.id) as session:
        cart = await open_cart(session, person)
        if instead_of is not None and instead_of != dish_id:
            await _take_out(session, person, instead_of)
        if quantity == 0:
            await _take_out(session, person, dish_id)
            # An empty cart belongs to no restaurant.
            await session.execute(
                update(CartRow)
                .where(
                    CartRow.user_id == person.id,
                    ~exists().where(_my_items(person)),
                    ~exists().where(_friends_items(person)),
                )
                .values(restaurant_id=None)
            )
        else:
            await _put_in(session, counter, person, cart, dish_id, quantity, leaving)
        return await _read(session, counter, person)


async def _take_out(session: AsyncSession, person: Person, dish_id: str) -> None:
    await session.execute(
        delete(CartItemRow).where(_my_items(person), CartItemRow.dish_id == dish_id)
    )


async def _put_in(
    session: AsyncSession,
    counter: Counter,
    person: Person,
    cart: CartRow,
    dish_id: str,
    quantity: int,
    leaving: str | None,
) -> None:
    row = (
        await session.execute(
            _WHO.add_columns(DishRow, *_RESTAURANT)
            .outerjoin(DishRow, DishRow.id == dish_id)
            .outerjoin(RestaurantRow, RestaurantRow.id == DishRow.restaurant_id)
            .where(UserRow.id == person.id)
        )
    ).one()
    if row.DishRow is None:
        raise NoSuchDish
    customer = _customer(row.UserRow, row.UserPlaceRow, cart)
    if customer is None:
        raise Refused(
            Refusal(
                reason=No.ASK_ALLERGIES_FIRST,
                detail="First tell Twiggy what you eat, your allergies and your city.",
            )
        )
    dish, restaurant = _dish(row.DishRow), _restaurant(row)
    if found := problems(dish, restaurant, customer.rules):
        raise Refused(
            Refusal(
                reason=found[0].reason,
                detail=" ".join(p.detail for p in found),
                problems=found,
                instead=counter.explorer.instead_of(
                    dish_id,
                    customer.rules,
                    restaurant_id=cart.restaurant_id or restaurant.id,
                    home=customer.home,
                ),
            )
        )
    most = counter.policies.most_of_one_dish
    if quantity > most:
        raise Refused(Refusal(reason=No.TOO_MANY, detail=f"At most {most} of one dish."))

    changing = _changing(row)
    if changing is not None and changing.restaurant.id != restaurant.id:
        raise Refused(
            Refusal(
                reason=No.CHANGING_ORDER,
                detail=f"Order {changing.order_id} stays with {changing.restaurant.name}. To order "
                f"from {restaurant.name}, first keep or cancel that order.",
                restaurant=changing.restaurant,
            )
        )
    if cart.restaurant_id != restaurant.id:
        still = await session.execute(
            select(*_RESTAURANT).where(
                RestaurantRow.id == cart.restaurant_id,
                exists().where(_my_items(person)) | exists().where(_friends_items(person)),
            )
        )
        if (old := still.first()) is not None:
            if leaving != cart.restaurant_id:
                now_from = _from(_restaurant(old))
                raise Refused(
                    Refusal(
                        reason=No.OTHER_RESTAURANT,
                        detail=f"The cart has dishes from {now_from.name}. One order comes from "
                        f"one restaurant. Ask before starting over with {restaurant.name}.",
                        restaurant=now_from,
                    )
                )
            await session.execute(delete(CartItemRow).where(_my_items(person)))
            await session.execute(delete(PartyItemRow).where(_friends_items(person)))
        await session.execute(
            update(CartRow).where(CartRow.user_id == person.id).values(restaurant_id=restaurant.id)
        )
    amount = {"quantity": quantity, "added_by": person.name}
    await session.execute(
        insert(CartItemRow)
        .values(user_id=person.id, dish_id=dish.id, restaurant_id=restaurant.id, **amount)
        .on_conflict_do_update(index_elements=["user_id", "dish_id"], set_=amount)
    )


async def take_extra_care(
    engine: AsyncEngine,
    counter: Counter,
    person: Person,
    diet: Diet | None,
    avoid: Collection[Allergen],
) -> Cart:
    """Makes the rules of this one order stricter. Safer needs no question, so an AI may do it.

    There is no way to loosen them again except emptying the cart, and the profile always stays
    in force.
    """
    async with user_scope(engine, person.id) as session:
        cart = await open_cart(session, person)
        before = Diet(cart.diet) if cart.diet else None
        stricter = diet if diet and (before is None or not is_looser(diet, than=before)) else before
        await session.execute(
            update(CartRow)
            .where(CartRow.user_id == person.id)
            .values(diet=stricter, avoid=sorted({*cart.avoid, *avoid}))
        )
        return await _read(session, counter, person)


async def empty_cart(engine: AsyncEngine, counter: Counter, person: Person) -> Cart:
    async with user_scope(engine, person.id) as session:
        cart = await open_cart(session, person)
        if cart.changing is not None:
            await let_go(session, counter.policies, person, cart.changing)
        await clear_cart(session, person)
        return await _read(session, counter, person)


async def let_go(
    session: AsyncSession, policies: Policies, person: Person, order_id: str, *, now: bool = False
) -> None:
    """Ends holding an order. It goes on as it was, after what is left of the normal time."""
    if_held = OrderRow.held_at.is_not(None)
    normal = OrderRow.placed_at + timedelta(minutes=policies.change_minutes)
    await session.execute(
        update(OrderRow)
        .where(OrderRow.id == order_id, still_open(), *(() if now else (if_held,)))
        .values(
            held_at=None,
            kitchen_at=func.clock_timestamp()
            if now
            else func.greatest(normal, func.clock_timestamp()),
            changed_by=person.name,
        )
    )


async def clear_cart(session: AsyncSession, person: Person, **then: Any) -> None:
    """Takes everything out. `then` is what the empty cart is for, usually nothing."""
    empty: dict[str, Any] = {"restaurant_id": None, "diet": None, "avoid": [], "changing": None}
    await session.execute(delete(CartItemRow).where(_my_items(person)))
    await session.execute(delete(PartyItemRow).where(_friends_items(person)))
    await session.execute(
        update(CartRow)
        .where(CartRow.user_id == person.id)
        .values({**empty, **then, "version": CartRow.version + 1})
    )
