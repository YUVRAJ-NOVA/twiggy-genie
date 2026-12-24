"""Keeps a recent copy of the menu in memory, so browsing does not hit the database each time.

Only browsing uses this copy. Carts and orders always check the database itself.
"""

import asyncio
import logging
import time
from typing import NamedTuple

from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.catalogue import read_catalogue
from twiggy.db import session_scope
from twiggy.explore import Explorer
from twiggy.menu import Menu
from twiggy.policies import Policies, PoliciesMissing, current_policies
from twiggy.search import Searcher
from twiggy.understand import Reader, Words, load_words

log = logging.getLogger(__name__)


class Counter(NamedTuple):
    """Everything a customer can ask about the menu."""

    menu: Menu
    explorer: Explorer
    searcher: Searcher
    words: Words
    policies: Policies


class Kitchen:
    def __init__(
        self, engine: AsyncEngine, fresh_seconds: float = 30, too_old_seconds: float = 300
    ) -> None:
        self._engine = engine
        self._fresh_seconds = fresh_seconds
        self._too_old_seconds = too_old_seconds
        self._refreshing: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._loaded_at = 0.0
        self._words = load_words()
        self._counter: Counter | None = None

    async def _load(self) -> Counter:
        try:
            async with session_scope(self._engine) as session:
                policies = await current_policies(session)
                data = await read_catalogue(session)
        except ProgrammingError as problem:  # The tables do not exist yet.
            raise PoliciesMissing from problem
        menu = Menu(data, policies.travel_speed_kmh, policies.furthest_home_km)
        reader = Reader(menu, self._words)
        searcher = Searcher(menu, reader, policies)
        return Counter(menu, Explorer(menu), searcher, self._words, policies)

    async def open(self) -> Counter:
        """Someone typing must never wait for the database, so a refresh runs in the background."""
        age = time.monotonic() - self._loaded_at
        if self._counter is None or age >= self._too_old_seconds:
            return await self._refresh()
        if age >= self._fresh_seconds and (self._refreshing is None or self._refreshing.done()):
            self._refreshing = asyncio.create_task(self._try_refresh())
        return self._counter

    async def _refresh(self) -> Counter:
        async with self._lock:
            if self._counter is None or time.monotonic() - self._loaded_at >= self._fresh_seconds:
                self._counter = await self._load()
                self._loaded_at = time.monotonic()
            return self._counter

    async def _try_refresh(self) -> None:
        try:
            await self._refresh()
        except Exception:
            # The old menu stays in use until it is too old; then the error reaches the user.
            log.exception("Could not refresh the menu")

    async def close(self) -> None:
        if self._refreshing is not None:
            self._refreshing.cancel()
            await asyncio.gather(self._refreshing, return_exceptions=True)
