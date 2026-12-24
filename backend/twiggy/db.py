"""Connects to Postgres."""

import ssl
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import certifi
from sqlalchemy import event, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from twiggy.settings import Settings


class DatabaseNotSet(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "TWIGGY_DATABASE_URL is empty. Copy .env.example to .env and paste your Neon "
            "connection string there. README.md shows how."
        )


def clean_url(raw: str) -> tuple[URL, bool]:
    """Accepts the string exactly as Neon shows it. Returns the address and whether to use TLS.

    - The driver takes TLS as an argument, not as "sslmode" inside the address.
    - "-pooler" hosts share connections between clients, which breaks migrations. This is one
      long-running server with its own small pool, so it connects directly.
    """
    url = make_url(raw.strip().strip("\"'"))
    host = url.host or ""
    tls = url.query.get("sslmode", "disable") not in ("disable", "allow", "prefer")
    first, dot, rest = host.partition(".")
    url = url.set(
        drivername="postgresql+asyncpg",
        host=first.removesuffix("-pooler") + dot + rest,
        # On Linux and Mac, a local server is reached through a folder instead of a host name.
        query={"host": url.query["host"]} if "host" in url.query else {},
    )
    return url, tls or host.endswith(".neon.tech")


def create_engine(settings: Settings) -> AsyncEngine:
    if settings.database_url is None:
        raise DatabaseNotSet
    url, tls = clean_url(settings.database_url.get_secret_value())
    # This also checks that we are really talking to our own database. The certifi list is used
    # because Windows may not have every root certificate ready.
    connect_args: dict[str, object] = {
        "timeout": 20,
        "ssl": ssl.create_default_context(cafile=certifi.where()) if tls else False,
    }
    engine = create_async_engine(
        url,
        pool_size=5,
        max_overflow=5,
        # Neon sleeps when idle and drops connections, so test each one before using it.
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    if settings.database_schema is not None:
        _use_schema(engine, settings.database_schema)
    return engine


def _use_schema(engine: AsyncEngine, schema: str) -> None:
    """Picks the schema with SQL on every new connection.

    Neon silently ignores a search_path that is sent while connecting.
    """

    def on_connect(connection: Any, _record: object) -> None:
        cursor = connection.cursor()
        cursor.execute(f"SET search_path TO {schema}")  # Settings allow only a-z, 0-9 and _
        cursor.close()
        connection.commit()

    event.listen(engine.sync_engine, "connect", on_connect)


@asynccontextmanager
async def session_scope(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """One transaction: everything inside is saved together, or nothing is."""
    async with async_sessionmaker(engine, expire_on_commit=False).begin() as session:
        yield session


@asynccontextmanager
async def user_scope(engine: AsyncEngine, user_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    """One transaction that can touch only this person's rows, even if a query forgets to filter.

    Neon's own login ignores row-level security, so policies alone would protect nothing. Inside
    this transaction we give up that power and become "twiggy_user", which must obey them.
    """
    async with session_scope(engine) as session:
        # The same as SET LOCAL ROLE, but both in one trip to the database.
        await session.execute(
            text(
                "SELECT set_config('role', 'twiggy_user', true), "
                "set_config('twiggy.user_id', :id, true)"
            ),
            {"id": str(user_id)},
        )
        yield session
