"""Connects to Postgres."""

import ssl
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg
import certifi
from sqlalchemy import event, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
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


class PersonGone(Exception):
    """The account was deleted a moment ago, but someone still holds a pass for it."""


def clean_url(raw: str) -> tuple[URL, bool]:
    """Accepts the string exactly as Neon shows it. Returns the address and whether to use TLS.

    - The driver takes TLS as an argument, not as "sslmode" inside the address.
    - "-pooler" hosts share connections between clients, which breaks migrations and LISTEN. Each
      server answers many people at once with its own small pool, so it connects directly.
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


def _where_and_how(settings: Settings) -> tuple[URL, dict[str, Any]]:
    if settings.database_url is None:
        raise DatabaseNotSet
    url, tls = clean_url(settings.database_url.get_secret_value())
    # This also checks that we are really talking to our own database. The certifi list is used
    # because Windows may not have every root certificate ready.
    secure = ssl.create_default_context(cafile=certifi.where()) if tls else False
    return url, {"timeout": 20, "ssl": secure}


async def connect_directly(settings: Settings) -> asyncpg.Connection:
    """One connection outside the pool, for something that stays open for minutes."""
    url, how = _where_and_how(settings)
    return await asyncpg.connect(
        host=url.query.get("host") or url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
        **how,
    )


def create_engine(settings: Settings) -> AsyncEngine:
    url, connect_args = _where_and_how(settings)
    engine = create_async_engine(
        url,
        pool_size=5,
        max_overflow=5,
        connect_args=connect_args,
    )
    _test_rested_connections(engine)
    if settings.database_schema is not None:
        _use_schema(engine, settings.database_schema)
    return engine


def _test_rested_connections(engine: AsyncEngine, after_seconds: float = 20) -> None:
    """Neon sleeps when idle and drops connections, so test one that was not used for a while.

    The built-in "pool_pre_ping" does this before every single use. That was 6 of the 13 trips to
    the database for one look at the cart. It uses the normal clock, because the other one can
    stand still while a server is paused.
    """
    pool = engine.sync_engine

    def on_checkin(_connection: object, record: Any) -> None:
        record.info["rests_since"] = time.time()

    def on_checkout(connection: Any, record: Any, _proxy: object) -> None:
        if time.time() - record.info.get("rests_since", time.time()) <= after_seconds:
            return
        try:
            pool.dialect.do_ping(connection)
        except pool.dialect.loaded_dbapi.Error:
            raise DisconnectionError from None  # The pool then opens a new one by itself.

    event.listen(pool, "checkin", on_checkin)
    event.listen(pool, "checkout", on_checkout)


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
async def quick_look(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """For a single question that changes nothing. Without a transaction it is one trip to the
    database instead of three."""
    async with engine.connect() as connection:
        yield await connection.execution_options(isolation_level="AUTOCOMMIT")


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
        # The same as SET LOCAL ROLE, but everything in one trip to the database.
        still_here = await session.scalar(
            text(
                "SELECT EXISTS (SELECT FROM users WHERE id = CAST(CAST(:id AS text) AS uuid)), "
                "set_config('role', 'twiggy_user', true), "
                "set_config('twiggy.user_id', :id, true)"
            ),
            {"id": str(user_id)},
        )
        if not still_here:
            raise PersonGone
        yield session
