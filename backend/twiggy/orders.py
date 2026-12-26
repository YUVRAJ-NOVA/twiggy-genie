"""The bill, the order, and everything that can happen to it.

`preview` shows a bill and gives out a confirmation id. `place` turns that id into an order, or
into a change of one, once, if nothing on the bill has changed. Both the AI and the website go
through here, and Postgres refuses an order without a valid confirmation even if this file has a
bug.

The simulator is a clock. An order knows when the kitchen starts, how long it cooks and how long
the ride takes, so its status follows from the time. No worker has to run, a restart changes
nothing, and two servers can never disagree.
"""

import hashlib
import json
import math
import secrets
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from sqlalchemy import delete, func, insert, literal, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.accounts import Person
from twiggy.carts import (
    Cart,
    Customer,
    Eater,
    From,
    OnlyThisOrder,
    clear_cart,
    let_go,
    look_at_cart,
    open_cart,
)
from twiggy.dataset import Allergen, VegType
from twiggy.db import user_scope
from twiggy.kitchen import Counter
from twiggy.policies import Policies
from twiggy.safety import Diet, Problem, Reason, Rules, problems
from twiggy.tables import (
    CartItemRow,
    CartRow,
    ConfirmationRow,
    DishRow,
    OrderItemRow,
    OrderPaymentRow,
    OrderRow,
    PartyItemRow,
    PartyRow,
    UserRow,
)

ID_START = "cnf_"
JUST_FINISHED = timedelta(minutes=2)
# Without letters and numbers that look or sound alike.
READABLE = "23456789ABCDEFGHJKMNPQRSTVWXYZ"


class AskAgain(StrEnum):
    HIGH_VALUE = "high_value"
    OVER_BUDGET = "over_budget"


class SecondQuestion(BaseModel):
    """One yes is not enough for this order. The person must hear this and agree."""

    reason: AskAgain
    detail: str


class BillLine(BaseModel):
    dish_id: str
    eater: Eater | None = None
    """The friend who gets it. None: whoever orders."""
    food: str
    name: str
    quantity: int
    price: int
    veg_type: VegType
    allergens: list[Allergen]


class Safety(BaseModel):
    """The rules every dish on this bill was checked against."""

    diet: Diet
    avoid: list[Allergen]
    only_this_order: OnlyThisOrder


class Change(BaseModel):
    """This bill changes an order that was already placed."""

    order_id: str
    paid: int
    difference: int
    """Above zero: still to pay. Below zero: money back."""


class Bill(BaseModel):
    confirmation_id: str
    """Works once, only for this bill, until `expires_at`."""
    expires_at: datetime
    seconds_left: int
    restaurant: From
    lines: list[BillLine]
    total: int
    """Whole rupees, with nothing added."""
    minutes: int
    city: str
    address: str | None
    """Always from the saved profile. None: no address is saved for this city yet."""
    budget: int | None
    ask_again: list[SecondQuestion]
    safety: Safety
    change: Change | None
    """None: this is a new order."""


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Payment(BaseModel):
    amount: int
    """Below zero: money back."""
    reason: str
    by: str
    at: datetime


class Times(BaseModel):
    """When each status begins."""

    ACCEPTED: datetime
    PREPARING: datetime
    OUT_FOR_DELIVERY: datetime
    DELIVERED: datetime


class Order(BaseModel):
    id: str
    status: OrderStatus
    restaurant: From
    lines: list[BillLine]
    total: int
    minutes: int
    """Cooking and riding, counted from when the kitchen starts."""
    minutes_left: int
    city: str
    address: str | None
    placed_at: datetime
    placed_by: str
    """website, or the name of the AI assistant's key"""
    diet: Diet
    avoid: list[Allergen]
    on_hold: bool
    can_change: bool
    can_cancel: bool
    change_seconds_left: int
    times: Times
    now: datetime
    """The database's clock, for a countdown on a device whose clock is wrong."""
    seconds_per_minute: int
    payments: list[Payment]
    refunded: int
    warnings: list[str]
    """Dishes that are not safe under the rules the person has now, for example a new allergy."""


class NoOrder(StrEnum):
    EMPTY_CART = "empty_cart"
    CART_HAS_PROBLEMS = "cart_has_problems"
    UNKNOWN_CONFIRMATION = "unknown_confirmation"
    EXPIRED = "expired"
    CHANGED = "changed"
    ALREADY_ORDERED = "already_ordered"
    ASK_AGAIN = "ask_again"
    TOO_LATE = "too_late"
    CART_NOT_EMPTY = "cart_not_empty"


class OrderRefusal(BaseModel):
    reason: NoOrder
    detail: str
    problems: list[Problem] = []
    ask_again: list[SecondQuestion] = []
    order: Order | None = None
    """With `already_ordered`: the order that this confirmation id has opened."""


ORDER_ID = r"^TW[0-9A-Z]{8}$"


class NoSuchOrder(Exception):
    pass


class OrderRefused(Exception):
    def __init__(self, reason: NoOrder, detail: str, **more: Any) -> None:
        super().__init__(detail)
        self.refusal = OrderRefusal(reason=reason, detail=detail, **more)


def _hash(confirmation_id: str) -> str:
    return hashlib.sha256(confirmation_id.encode()).hexdigest()


def _fingerprint(customer: Customer, cart: Cart) -> str:
    """Changes with everything the person saw and agreed to."""
    seen = {
        "cart": cart.version,
        "restaurant": cart.restaurant and cart.restaurant.id,
        "lines": [
            [line.dish_id, line.quantity, line.price, *([str(line.eater.id)] if line.eater else [])]
            for line in cart.lines
        ],
        "total": cart.total,
        "to": [customer.rules.city, customer.address, customer.home],
        "rules": [customer.rules.diet, sorted(customer.rules.avoid)],
        "budget": customer.budget,
        "changes": cart.changing and [cart.changing.order_id, cart.changing.paid],
    }
    return hashlib.sha256(json.dumps(seen, sort_keys=True).encode()).hexdigest()


def _second_questions(cart: Cart, policies: Policies) -> list[SecondQuestion]:
    questions = []
    if cart.total > policies.ask_again_above:
        questions.append(
            SecondQuestion(
                reason=AskAgain.HIGH_VALUE,
                detail=f"₹{cart.total} is a large order, above ₹{policies.ask_again_above}.",
            )
        )
    if cart.over_budget_by:
        questions.append(
            SecondQuestion(
                reason=AskAgain.OVER_BUDGET,
                detail=f"₹{cart.total} is ₹{cart.over_budget_by} over the budget of "
                f"₹{cart.budget}.",
            )
        )
    return questions


def _ready(customer: Customer | None, cart: Cart) -> tuple[Customer, From, int]:
    """The parts of a cart that can be ordered. Refuses every other cart."""
    if customer is None or cart.restaurant is None or not cart.lines:
        raise OrderRefused(
            NoOrder.EMPTY_CART,
            "Nothing is left. To give up the whole order, cancel it."
            if cart.changing
            else "The cart is empty.",
        )
    if not cart.can_order or cart.minutes is None:
        found = [problem for line in cart.lines for problem in line.problems]
        raise OrderRefused(
            NoOrder.CART_HAS_PROBLEMS,
            " ".join(problem.detail for problem in found),
            problems=found,
        )
    return customer, cart.restaurant, cart.minutes


def _bill_lines(cart: Cart) -> list[BillLine]:
    return [
        BillLine.model_validate({name: getattr(line, name) for name in BillLine.model_fields})
        for line in cart.lines
    ]


async def preview(engine: AsyncEngine, counter: Counter, person: Person) -> Bill:
    """Orders nothing. It only shows what would be ordered."""
    confirmation_id = ID_START + secrets.token_urlsafe(18)
    async with user_scope(engine, person.id) as session:
        customer, cart = await look_at_cart(session, counter, person)
        customer, restaurant, minutes = _ready(customer, cart)
        life = timedelta(minutes=counter.policies.confirmation_minutes)
        await session.execute(
            delete(ConfirmationRow).where(
                ConfirmationRow.user_id == person.id,
                ConfirmationRow.used_at.is_(None),
                ConfirmationRow.expires_at < func.now() - timedelta(days=1),
            )
        )
        expires_at = await session.execute(
            insert(ConfirmationRow)
            .values(
                user_id=person.id,
                hash=_hash(confirmation_id),
                fingerprint=_fingerprint(customer, cart),
                total=cart.total,
                made_by=person.name,
                order_id=cart.changing.order_id if cart.changing else None,
                # The database's own clock, so our server's clock may be wrong.
                expires_at=func.now() + life,
            )
            .returning(ConfirmationRow.expires_at)
        )
    return Bill(
        confirmation_id=confirmation_id,
        expires_at=expires_at.scalar_one(),
        seconds_left=int(life.total_seconds()),
        restaurant=restaurant,
        lines=_bill_lines(cart),
        total=cart.total,
        minutes=minutes,
        city=customer.rules.city,
        address=customer.address,
        budget=customer.budget,
        ask_again=_second_questions(cart, counter.policies),
        safety=Safety(
            diet=customer.rules.diet,
            avoid=sorted(customer.rules.avoid),
            only_this_order=customer.extra,
        ),
        change=Change(
            order_id=cart.changing.order_id,
            paid=cart.changing.paid,
            difference=cart.total - cart.changing.paid,
        )
        if cart.changing
        else None,
    )


async def place(
    engine: AsyncEngine,
    counter: Counter,
    person: Person,
    confirmation_id: str,
    approved_total: int | None = None,
) -> Order:
    """Checks everything again, because minutes may have passed since the bill.

    A large or over-budget order is always refused the first time, whatever is sent along. The
    second time, `approved_total` must repeat the exact amount that the person agreed to.
    """
    async with user_scope(engine, person.id) as session:
        # The lock lets two orders with the same id through only one after the other.
        await session.execute(
            select(CartRow.version).where(CartRow.user_id == person.id).with_for_update()
        )
        found = (
            await session.execute(
                select(
                    ConfirmationRow, (ConfirmationRow.expires_at > func.now()).label("is_valid")
                ).where(
                    ConfirmationRow.user_id == person.id,
                    ConfirmationRow.hash == _hash(confirmation_id),
                    ConfirmationRow.made_by == person.name,
                )
            )
        ).one_or_none()
        if found is None:
            # The same answer for "made up" and "belongs to someone else".
            raise OrderRefused(
                NoOrder.UNKNOWN_CONFIRMATION,
                "This confirmation id is not valid. Show a new preview first.",
            )
        confirmation: ConfirmationRow = found.ConfirmationRow
        if confirmation.used_at is not None:
            [order] = await _orders(session, counter, OrderRow.id == confirmation.order_id)
            raise OrderRefused(
                NoOrder.ALREADY_ORDERED,
                f"This was already ordered: {order.id}. Nothing was ordered twice.",
                order=order,
            )
        if not found.is_valid:
            raise OrderRefused(
                NoOrder.EXPIRED, "This preview is too old. Show a new one and ask again."
            )
        customer, cart = await look_at_cart(session, counter, person)
        customer, restaurant, _ = _ready(customer, cart)
        if confirmation.fingerprint != _fingerprint(customer, cart):
            raise OrderRefused(
                NoOrder.CHANGED,
                "The cart, the address or the rules changed after the preview. "
                "Show a new one and ask again.",
            )
        questions = _second_questions(cart, counter.policies)
        approved = confirmation.asked_at is not None and approved_total == cart.total
        if not questions or approved:
            save = _change if cart.changing else _open
            order_id = await save(
                session, counter, person, confirmation, customer, restaurant, cart
            )
            await clear_cart(session, person)
            if not cart.changing:
                # The party is over. The friends now see how far their food is.
                await session.execute(
                    update(PartyRow)
                    .where(PartyRow.host_id == person.id, PartyRow.closed_at.is_(None))
                    .values(closed_at=func.now(), order_id=order_id)
                )
            [order] = await _orders(session, counter, OrderRow.id == order_id)
            return order
        await session.execute(
            update(ConfirmationRow)
            .where(ConfirmationRow.id == confirmation.id)
            .values(asked_at=func.now())
        )
    # Outside the transaction, so that "asked" is remembered although nothing was ordered.
    raise OrderRefused(
        NoOrder.ASK_AGAIN,
        " ".join(q.detail for q in questions)
        + " Ask the person again. Only after a clear yes, repeat with "
        + f"approved_total={cart.total}.",
        ask_again=questions,
    )


async def _open(
    session: AsyncSession,
    counter: Counter,
    person: Person,
    confirmation: ConfirmationRow,
    customer: Customer,
    restaurant: From,
    cart: Cart,
) -> str:
    rules = counter.policies
    order_id = "TW" + "".join(secrets.choice(READABLE) for _ in range(8))
    await session.execute(
        insert(OrderRow).values(
            id=order_id,
            user_id=person.id,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            city=customer.rules.city,
            seconds_per_minute=rules.seconds_per_minute,
            kitchen_at=func.now() + timedelta(minutes=rules.change_minutes),
            placed_by=person.name,
            **_agreed(confirmation, customer, cart, counter),
        )
    )
    await _add_lines(session, person, order_id, 1, cart)
    return order_id


async def _change(
    session: AsyncSession,
    counter: Counter,
    person: Person,
    confirmation: ConfirmationRow,
    customer: Customer,
    _restaurant: From,
    cart: Cart,
) -> str:
    """The same order with other dishes. The ledger pays or refunds the difference by itself."""
    rules = counter.policies
    revision = await session.execute(
        update(OrderRow)
        .where(OrderRow.id == confirmation.order_id)
        .values(
            revision=OrderRow.revision + 1,
            held_at=None,
            # One more minute to think again, but never longer than an order can be held.
            kitchen_at=func.least(
                OrderRow.placed_at + timedelta(minutes=rules.hold_minutes),
                func.greatest(
                    OrderRow.placed_at + timedelta(minutes=rules.change_minutes),
                    func.now() + timedelta(minutes=1),
                ),
            ),
            changed_by=person.name,
            **_agreed(confirmation, customer, cart, counter),
        )
        .returning(OrderRow.id, OrderRow.revision)
    )
    order_id, number = revision.one()
    await _add_lines(session, person, order_id, number, cart)
    return str(order_id)


def _agreed(
    confirmation: ConfirmationRow, customer: Customer, cart: Cart, counter: Counter
) -> dict[str, Any]:
    """What was on the bill."""
    return {
        "confirmation_id": confirmation.id,
        "address": customer.address,
        "lat": customer.home.lat if customer.home else None,
        "lng": customer.home.lng if customer.home else None,
        "total": cart.total,
        "minutes": cart.minutes,
        "prep_minutes": max(
            counter.menu.by_id[line.dish_id].dish.prep_minutes for line in cart.lines
        ),
        "diet": customer.rules.diet,
        "avoid": sorted(customer.rules.avoid),
    }


async def _add_lines(
    session: AsyncSession, person: Person, order_id: str, revision: int, cart: Cart
) -> None:
    same = {"order_id": order_id, "revision": revision, "user_id": person.id}
    await session.execute(
        insert(OrderItemRow).values(
            [
                {
                    **line.model_dump(mode="json", exclude={"eater"}),
                    **same,
                    "place": place,
                    "eater_id": line.eater.id if line.eater else None,
                    "eater_name": line.eater.name if line.eater else None,
                }
                for place, line in enumerate(_bill_lines(cart))
            ]
        )
    )


# ---------- hold, go on, cancel ----------


async def _open_order(
    session: AsyncSession, counter: Counter, person: Person, order_id: str
) -> tuple[CartRow, Order]:
    """Everything that changes an order locks the cart of its owner first. So two changes at the
    same moment wait for each other, and the order needs no lock of its own."""
    cart = await open_cart(session, person)
    found = await _orders(session, counter, OrderRow.user_id == person.id, OrderRow.id == order_id)
    if not found:
        raise NoSuchOrder
    return cart, found[0]


def _too_late(order: Order) -> OrderRefused:
    what = {
        OrderStatus.ACCEPTED: "The kitchen has already accepted it.",
        OrderStatus.PREPARING: "The kitchen is already cooking.",
        OrderStatus.OUT_FOR_DELIVERY: "It is already on the way.",
        OrderStatus.DELIVERED: "It was already delivered.",
        OrderStatus.CANCELLED: "It was already cancelled.",
    }
    return OrderRefused(
        NoOrder.TOO_LATE,
        f"Order {order.id} cannot be changed. {what.get(order.status, '')}".strip(),
        order=order,
    )


async def hold(
    engine: AsyncEngine,
    counter: Counter,
    person: Person,
    order_id: str,
    *,
    replace_cart: bool = False,
) -> Order:
    """The kitchen waits, and the dishes go back into the cart to be changed.

    Nothing about the order changes yet. That needs a new bill and a new confirmation. If the
    person does nothing, the kitchen starts with the order as it was.
    """
    async with user_scope(engine, person.id) as session:
        cart, order = await _open_order(session, counter, person, order_id)
        if not order.can_change:
            raise _too_late(order)
        if cart.changing == order_id:
            return order
        if cart.changing is not None:
            await let_go(session, counter.policies, person, cart.changing)
        elif cart.restaurant_id is not None and not replace_cart:
            raise OrderRefused(
                NoOrder.CART_NOT_EMPTY,
                "The cart already has dishes for another order. Ask before emptying it.",
                order=order,
            )
        await session.execute(
            update(OrderRow)
            .where(OrderRow.id == order_id)
            .values(
                held_at=func.clock_timestamp(),
                kitchen_at=OrderRow.placed_at + timedelta(minutes=counter.policies.hold_minutes),
                changed_by=person.name,
            )
        )
        await clear_cart(
            session,
            person,
            restaurant_id=order.restaurant.id,
            diet=order.diet,
            avoid=order.avoid,
            changing=order_id,
        )
        # A dish that is not safe or not on sale any more stays out.
        for mine in (True, False):
            who = OrderItemRow.user_id if mine else OrderItemRow.eater_id
            lines = (
                select(
                    OrderItemRow.user_id,
                    OrderItemRow.dish_id,
                    DishRow.restaurant_id,
                    OrderItemRow.quantity,
                    literal(order.placed_by) if mine else OrderItemRow.eater_id,
                )
                .join(DishRow, DishRow.id == OrderItemRow.dish_id)
                .join(OrderRow, OrderRow.id == OrderItemRow.order_id)
                .where(
                    OrderItemRow.order_id == order_id,
                    OrderItemRow.revision == OrderRow.revision,
                    OrderItemRow.eater_id.is_(None) == mine,
                    func.may_eat(OrderItemRow.user_id, OrderItemRow.dish_id, who),
                )
                .order_by(OrderItemRow.place)
            )
            columns = ["dish_id", "restaurant_id", "quantity"]
            await session.execute(
                insert(CartItemRow).from_select(["user_id", *columns, "added_by"], lines)
                if mine
                else insert(PartyItemRow).from_select(["host_id", *columns, "eater_id"], lines)
            )
        [order] = await _orders(session, counter, OrderRow.id == order_id)
        return order


async def go_on(
    engine: AsyncEngine, counter: Counter, person: Person, order_id: str, *, start_now: bool
) -> Order:
    """Ends holding without a change. With `start_now` nobody waits for the rest of the time."""
    async with user_scope(engine, person.id) as session:
        cart, order = await _open_order(session, counter, person, order_id)
        if not order.can_change:
            raise _too_late(order)
        await let_go(session, counter.policies, person, order_id, now=start_now)
        if cart.changing == order_id:
            await clear_cart(session, person)
        [order] = await _orders(session, counter, OrderRow.id == order_id)
        return order


async def cancel(engine: AsyncEngine, counter: Counter, person: Person, order_id: str) -> Order:
    """Possible until the cooking starts, and then all the money goes back."""
    async with user_scope(engine, person.id) as session:
        cart, order = await _open_order(session, counter, person, order_id)
        if order.status is OrderStatus.CANCELLED:
            return order  # Asked twice, for example after a lost answer.
        if not order.can_cancel:
            raise _too_late(order)
        if cart.changing == order_id:
            await clear_cart(session, person)
        await session.execute(
            update(OrderRow)
            .where(OrderRow.id == order_id)
            .values(cancelled_at=func.clock_timestamp(), changed_by=person.name)
        )
        [order] = await _orders(session, counter, OrderRow.id == order_id)
        return order


# ---------- reading ----------


def _status(row: Any, times: Times, now: datetime) -> OrderStatus:
    if row.cancelled_at is not None:
        return OrderStatus.CANCELLED
    reached = [OrderStatus.PLACED]
    reached += [OrderStatus(name) for name, begins in times if begins <= now]
    return reached[-1]


def progress(row: Any, now: datetime) -> tuple[Times, OrderStatus, int]:
    """When each status begins, the status now, and the minutes that are left."""
    minute = timedelta(seconds=row.seconds_per_minute)
    times = Times(
        ACCEPTED=row.kitchen_at,
        PREPARING=row.kitchen_at + minute,
        OUT_FOR_DELIVERY=row.kitchen_at + max(row.prep_minutes, 1) * minute,
        DELIVERED=row.kitchen_at + row.minutes * minute,
    )
    status = _status(row, times, now)
    left = min(row.minutes, math.ceil((times.DELIVERED - now) / minute))
    return times, status, 0 if status is OrderStatus.CANCELLED else max(0, left)


def _order(row: OrderRow, now: datetime) -> Order:
    times, status, left = progress(row, now)
    return Order(
        id=row.id,
        status=status,
        restaurant=From(id=row.restaurant_id, name=row.restaurant_name, city=row.city),
        lines=[],
        total=row.total,
        minutes=row.minutes,
        minutes_left=left,
        city=row.city,
        address=row.address,
        placed_at=row.placed_at,
        placed_by=row.placed_by,
        diet=Diet(row.diet),
        avoid=[Allergen(a) for a in row.avoid],
        on_hold=status is OrderStatus.PLACED and row.held_at is not None,
        can_change=status is OrderStatus.PLACED,
        can_cancel=status in (OrderStatus.PLACED, OrderStatus.ACCEPTED),
        change_seconds_left=max(0, int((row.kitchen_at - now).total_seconds()))
        if status is OrderStatus.PLACED
        else 0,
        times=times,
        now=now,
        seconds_per_minute=row.seconds_per_minute,
        payments=[],
        refunded=0,
        warnings=[],
    )


async def _orders(
    session: AsyncSession, counter: Counter, *which: Any, count: int = 1
) -> list[Order]:
    """Newest first. Row-level security already limits this to one person."""
    newest = (
        select(OrderRow.id)
        .where(*which)
        .order_by(OrderRow.placed_at.desc())
        .limit(count)
        .subquery()
    )
    payments = (
        select(
            func.json_agg(
                aggregate_order_by(
                    func.json_build_object(
                        *("amount", OrderPaymentRow.amount, "reason", OrderPaymentRow.reason),
                        *("by", OrderPaymentRow.by, "at", OrderPaymentRow.at),
                    ),
                    OrderPaymentRow.at,
                )
            )
        )
        .where(OrderPaymentRow.order_id == OrderRow.id)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(
            OrderRow,
            OrderItemRow,
            payments.label("payments"),
            func.clock_timestamp().label("now"),
            UserRow.diet,
            UserRow.allergens,
        )
        .join(newest, newest.c.id == OrderRow.id)
        .join(UserRow, UserRow.id == OrderRow.user_id)
        .join(
            OrderItemRow,
            (OrderItemRow.order_id == OrderRow.id) & (OrderItemRow.revision == OrderRow.revision),
        )
        .order_by(OrderRow.placed_at.desc(), OrderRow.id, OrderItemRow.place)
        .execution_options(populate_existing=True)
    )
    found: dict[str, Order] = {}
    for row in rows:
        if (order := found.get(row.OrderRow.id)) is None:
            order = found[row.OrderRow.id] = _order(row.OrderRow, row.now)
            order.payments = [Payment.model_validate(p) for p in row.payments or ()]
            order.refunded = -sum(p.amount for p in order.payments if p.amount < 0)
        item = row.OrderItemRow
        order.lines.append(
            BillLine(
                **{n: getattr(item, n) for n in BillLine.model_fields if n != "eater"},
                eater=Eater(id=item.eater_id, name=item.eater_name) if item.eater_id else None,
            )
        )
        # The rules of a friend are not the business of whoever reads this.
        if item.eater_id is None and order.status not in (
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ):
            rules = Rules(Diet(row.diet), frozenset(map(Allergen, row.allergens)), order.city)
            known = counter.menu.by_id.get(item.dish_id)
            found_now = problems(known.dish, known.restaurant, rules) if known else []
            order.warnings += [
                p.detail for p in found_now if p.reason in (Reason.ALLERGEN, Reason.DIET)
            ]
    return list(found.values())


async def list_orders(
    engine: AsyncEngine, counter: Counter, person: Person, count: int
) -> list[Order]:
    async with user_scope(engine, person.id) as session:
        return await _orders(session, counter, OrderRow.user_id == person.id, count=count)


async def current_orders(engine: AsyncEngine, counter: Counter, person: Person) -> list[Order]:
    """On the way, or finished a moment ago."""
    ends = OrderRow.kitchen_at + OrderRow.minutes * OrderRow.seconds_per_minute * timedelta(
        seconds=1
    )
    recent = func.coalesce(OrderRow.cancelled_at, ends) > func.now() - JUST_FINISHED
    async with user_scope(engine, person.id) as session:
        return await _orders(session, counter, OrderRow.user_id == person.id, recent, count=5)


async def read_order(engine: AsyncEngine, counter: Counter, person: Person, order_id: str) -> Order:
    async with user_scope(engine, person.id) as session:
        found = await _orders(
            session, counter, OrderRow.user_id == person.id, OrderRow.id == order_id
        )
    if not found:
        raise NoSuchOrder
    return found[0]


async def second_questions(
    engine: AsyncEngine, counter: Counter, person: Person, confirmation_id: str
) -> tuple[int, list[SecondQuestion]] | None:
    """What must be asked again before this bill can be ordered, and the exact amount.

    For a place that can ask the person directly, without an AI in between. It counts as asked.
    None if there is nothing to ask, or if the order would be refused anyway.
    """
    async with user_scope(engine, person.id) as session:
        customer, cart = await look_at_cart(session, counter, person)
        questions = _second_questions(cart, counter.policies)
        if customer is None or not questions:
            return None
        asked = await session.execute(
            update(ConfirmationRow)
            .where(
                ConfirmationRow.user_id == person.id,
                ConfirmationRow.hash == _hash(confirmation_id),
                ConfirmationRow.made_by == person.name,
                ConfirmationRow.fingerprint == _fingerprint(customer, cart),
                ConfirmationRow.used_at.is_(None),
                ConfirmationRow.expires_at > func.now(),
            )
            .values(asked_at=func.now())
            .returning(ConfirmationRow.id)
        )
        return (cart.total, questions) if asked.first() else None
