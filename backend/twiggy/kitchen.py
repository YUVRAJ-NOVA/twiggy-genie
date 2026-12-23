"""Keeps a recent copy of the menu in memory, so browsing does not hit the database each time.

Only browsing uses this copy. Carts and orders will always check the database itself.
"""

import asyncio
import time

from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.catalogue import read_catalogue
from twiggy.dataset import Dataset
from twiggy.db import session_scope
from twiggy.explore import Explorer
from twiggy.policies import PoliciesMissing, current_policies


class Kitchen:
    def __init__(self, engine: AsyncEngine, fresh_seconds: float = 30) -> None:
        self._engine = engine
        self._fresh_seconds = fresh_seconds
        self._lock = asyncio.Lock()
        self._loaded_at = 0.0
        self._menu: tuple[Dataset, Explorer] | None = None

    async def _load(self) -> tuple[Dataset, Explorer]:
        try:
            async with session_scope(self._engine) as session:
                policies = await current_policies(session)
                data = await read_catalogue(session)
        except ProgrammingError as problem:  # The tables do not exist yet.
            raise PoliciesMissing from problem
        return data, Explorer(data, policies.travel_speed_kmh)

    async def menu(self) -> tuple[Dataset, Explorer]:
        async with self._lock:
            if self._menu is None or time.monotonic() - self._loaded_at >= self._fresh_seconds:
                self._menu = await self._load()
                self._loaded_at = time.monotonic()
            return self._menu
