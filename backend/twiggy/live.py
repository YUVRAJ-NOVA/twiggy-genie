"""Tells open pages that something changed, so nobody has to press refresh.

Postgres itself rings the bell after every change to a cart, an order, a profile or a key, no matter
which server, page or AI assistant made it. A server listens only while somebody has a page open.
"""

import asyncio
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Person
from twiggy.db import connect_directly
from twiggy.kitchen import Counter
from twiggy.orders import Order, OrderStatus, current_orders
from twiggy.settings import Settings

log = logging.getLogger(__name__)

# After this time the browser connects again, with a new login proof. A server may not notice that
# someone has left, so this is also the longest time that it can work for nobody.
LONGEST = 120
# In case the bell is broken: orders on the way are looked up from time to time anyway.
LOOK_AGAIN = 20


class Bell:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        # The name that ring_bell() uses. Tests have their own schema, and so their own bell.
        self._channel = f"twiggy_{settings.database_schema or 'public'}"
        self._listening: defaultdict[uuid.UUID, set[asyncio.Event]] = defaultdict(set)
        self._wire: asyncpg.Connection | None = None
        self._connecting = asyncio.Lock()

    @asynccontextmanager
    async def listen(self, person_id: uuid.UUID) -> AsyncIterator[asyncio.Event]:
        event = asyncio.Event()
        self._listening[person_id].add(event)
        try:
            await self.connect()
            yield event
        finally:
            self._listening[person_id].discard(event)
            if not self._listening[person_id]:
                del self._listening[person_id]
            self._hang_up_if_alone()

    async def connect(self) -> None:
        """Does nothing if the wire works. Without it pages still work, only slower."""
        async with self._connecting:
            if self._wire and not self._wire.is_closed():
                return
            try:
                self._wire = await connect_directly(self._settings)
                self._wire.add_termination_listener(self._broken)
                await self._wire.add_listener(self._channel, self._ring)
            except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError):
                log.warning("The bell is not connected.", exc_info=True)
        self._hang_up_if_alone()

    def _ring(self, _wire: object, _process: int, _channel: str, person_id: str) -> None:
        for event in self._listening.get(uuid.UUID(person_id), ()):
            event.set()

    def _broken(self, _wire: object) -> None:
        """Neon ends connections when it falls asleep. Whoever is still there connects again."""
        for events in self._listening.values():
            for event in events:
                event.set()

    def _hang_up_if_alone(self) -> None:
        if self._wire and not self._listening:
            self._wire.terminate()
            self._wire = None


class News(BaseModel):
    orders: list[Order]
    # The cart, the profile or a key may be different as well.
    changed: bool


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
    async with bell.listen(person.id) as event:
        while (left := end - time.monotonic()) > 0:
            event.clear()
            await bell.connect()
            orders = await current_orders(engine, counter, person)
            yield News(orders=orders, changed=rang)
            wait = min(left, _until_next_status(orders), LOOK_AGAIN if orders else left)
            try:
                await asyncio.wait_for(event.wait(), wait)
                rang = True
            except TimeoutError:
                rang = False
