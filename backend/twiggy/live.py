"""Tells open pages that something changed, so nobody has to press refresh.

A bell rings when this server changes a cart or an order of a person, no matter if the website or
an AI assistant asked for it. With several servers, a page still looks for itself from time to
time.
"""

import asyncio
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Person
from twiggy.kitchen import Counter
from twiggy.orders import Order, OrderStatus, current_orders

# A login proof lives 5 minutes. After this time the browser connects again with a new one.
LONGEST = 240
LOOK_AGAIN = 20


class Bell:
    def __init__(self) -> None:
        self._listening: defaultdict[uuid.UUID, set[asyncio.Event]] = defaultdict(set)

    def ring(self, person_id: uuid.UUID) -> None:
        for event in self._listening.get(person_id, ()):
            event.set()

    @contextmanager
    def listen(self, person_id: uuid.UUID) -> Iterator[asyncio.Event]:
        event = asyncio.Event()
        self._listening[person_id].add(event)
        try:
            yield event
        finally:
            self._listening[person_id].discard(event)
            if not self._listening[person_id]:
                del self._listening[person_id]


class News(BaseModel):
    orders: list[Order]
    cart_changed: bool


def _until_next_status(orders: list[Order]) -> float:
    """Seconds until one of these orders moves on."""
    waits = [
        (begins - order.now).total_seconds()
        for order in orders
        if order.status is not OrderStatus.CANCELLED
        for _, begins in order.times
        if begins > order.now
    ]
    return min(waits, default=LONGEST) + 0.05


async def news(
    engine: AsyncEngine, counter: Counter, person: Person, bell: Bell
) -> AsyncIterator[News]:
    """The current orders now, at every new status, and whenever something was changed."""
    end = time.monotonic() + LONGEST
    rang = True
    with bell.listen(person.id) as event:
        while (left := end - time.monotonic()) > 0:
            event.clear()
            orders = await current_orders(engine, counter, person)
            yield News(orders=orders, cart_changed=rang)
            wait = min(left, _until_next_status(orders), LOOK_AGAIN if orders else left)
            try:
                await asyncio.wait_for(event.wait(), wait)
                rang = True
            except TimeoutError:
                rang = False
