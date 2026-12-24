"""The bill and the order.

`preview` shows a bill and gives out a confirmation id. `place` turns that id into an order, once,
if nothing on the bill has changed. Both the AI and the website go through here, and Postgres
refuses an order without a valid confirmation even if this file has a bug.
"""

import hashlib
import json
import secrets
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.accounts import Person
from twiggy.carts import Cart, Customer, From, OnlyThisOrder, clear_cart, look_at_cart
from twiggy.dataset import Allergen, VegType
from twiggy.db import user_scope
from twiggy.kitchen import Counter
from twiggy.policies import Policies
from twiggy.safety import Diet, Problem
from twiggy.tables import CartRow, ConfirmationRow, OrderItemRow, OrderRow, OrderStatus

ID_START = "cnf_"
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


class Order(BaseModel):
    id: str
    status: OrderStatus
    restaurant: From
    lines: list[BillLine]
    total: int
    minutes: int
    arrives_at: datetime
    city: str
    address: str | None
    placed_at: datetime
    placed_by: str
    """website, or the name of the AI assistant's key"""
    diet: Diet
    avoid: list[Allergen]


class NoOrder(StrEnum):
    EMPTY_CART = "empty_cart"
    CART_HAS_PROBLEMS = "cart_has_problems"
    UNKNOWN_CONFIRMATION = "unknown_confirmation"
    EXPIRED = "expired"
    CHANGED = "changed"
    ALREADY_ORDERED = "already_ordered"
    ASK_AGAIN = "ask_again"


class OrderRefusal(BaseModel):
    reason: NoOrder
    detail: str
    problems: list[Problem] = []
    ask_again: list[SecondQuestion] = []
    order: Order | None = None
    """With `already_ordered`: the order that this confirmation id has opened."""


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
        "lines": [[line.dish_id, line.quantity, line.price] for line in cart.lines],
        "total": cart.total,
        "to": [customer.rules.city, customer.address, customer.home],
        "rules": [customer.rules.diet, sorted(customer.rules.avoid)],
        "budget": customer.budget,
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
    if customer is None or cart.restaurant is None:
        raise OrderRefused(NoOrder.EMPTY_CART, "The cart is empty.")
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
            [order] = await _orders(session, OrderRow.confirmation_id == confirmation.id)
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
        customer, restaurant, minutes = _ready(customer, cart)
        if confirmation.fingerprint != _fingerprint(customer, cart):
            raise OrderRefused(
                NoOrder.CHANGED,
                "The cart, the address or the rules changed after the preview. "
                "Show a new one and ask again.",
            )
        questions = _second_questions(cart, counter.policies)
        approved = confirmation.asked_at is not None and approved_total == cart.total
        if not questions or approved:
            order_id = await _save(
                session, person, confirmation, customer, restaurant, cart, minutes
            )
            await clear_cart(session, person)
            [order] = await _orders(session, OrderRow.id == order_id)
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


async def _save(
    session: AsyncSession,
    person: Person,
    confirmation: ConfirmationRow,
    customer: Customer,
    restaurant: From,
    cart: Cart,
    minutes: int,
) -> str:
    order_id = "TW" + "".join(secrets.choice(READABLE) for _ in range(8))
    await session.execute(
        insert(OrderRow).values(
            id=order_id,
            user_id=person.id,
            confirmation_id=confirmation.id,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            city=customer.rules.city,
            address=customer.address,
            lat=customer.home.lat if customer.home else None,
            lng=customer.home.lng if customer.home else None,
            total=cart.total,
            minutes=minutes,
            diet=customer.rules.diet,
            avoid=sorted(customer.rules.avoid),
            placed_by=person.name,
        )
    )
    await session.execute(
        insert(OrderItemRow).values(
            [
                {**line.model_dump(mode="json"), "order_id": order_id, "user_id": person.id}
                | {"place": place}
                for place, line in enumerate(_bill_lines(cart))
            ]
        )
    )
    return order_id


async def _orders(session: AsyncSession, *which: Any, count: int = 1) -> list[Order]:
    """Newest first. Row-level security already limits this to one person."""
    newest = (
        select(OrderRow).where(*which).order_by(OrderRow.placed_at.desc()).limit(count).subquery()
    )
    rows = await session.execute(
        select(OrderRow, OrderItemRow)
        .join(newest, newest.c.id == OrderRow.id)
        .join(OrderItemRow, OrderItemRow.order_id == OrderRow.id)
        .order_by(OrderRow.placed_at.desc(), OrderRow.id, OrderItemRow.place)
    )
    found: dict[str, Order] = {}
    for row, item in rows:
        if row.id not in found:
            found[row.id] = Order(
                id=row.id,
                status=OrderStatus(row.status),
                restaurant=From(id=row.restaurant_id, name=row.restaurant_name, city=row.city),
                lines=[],
                total=row.total,
                minutes=row.minutes,
                arrives_at=row.placed_at + timedelta(minutes=row.minutes),
                city=row.city,
                address=row.address,
                placed_at=row.placed_at,
                placed_by=row.placed_by,
                diet=Diet(row.diet),
                avoid=[Allergen(a) for a in row.avoid],
            )
        found[row.id].lines.append(
            BillLine.model_validate({name: getattr(item, name) for name in BillLine.model_fields})
        )
    return list(found.values())


async def list_orders(engine: AsyncEngine, person: Person, count: int) -> list[Order]:
    async with user_scope(engine, person.id) as session:
        return await _orders(session, OrderRow.user_id == person.id, count=count)


async def read_order(engine: AsyncEngine, person: Person, order_id: str) -> Order | None:
    async with user_scope(engine, person.id) as session:
        found = await _orders(session, OrderRow.user_id == person.id, OrderRow.id == order_id)
        return found[0] if found else None
