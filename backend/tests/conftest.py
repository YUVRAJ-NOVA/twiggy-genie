"""Database tests run in a temporary schema and delete it afterwards. Real data stays untouched."""

import asyncio
import secrets
from collections.abc import AsyncIterator, Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db import create_engine
from twiggy.settings import Settings, get_settings
from twiggy.setup_db import migrate, seed


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _run_sql(settings: Settings, statement: str) -> object:
    engine = create_engine(settings)
    try:
        async with engine.begin() as connection:
            result = await connection.execute(text(statement))
            return result.scalar() if result.returns_rows else None
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def database() -> Iterator[Settings]:
    normal = get_settings()
    if normal.database_url is None:
        pytest.skip("TWIGGY_DATABASE_URL is not set, so database tests are skipped")

    schema = f"test_{secrets.token_hex(6)}"
    asyncio.run(_run_sql(normal, f"CREATE SCHEMA {schema}"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TWIGGY_DATABASE_SCHEMA", schema)
        get_settings.cache_clear()
        settings = get_settings()
        try:
            assert asyncio.run(_run_sql(settings, "SELECT current_schema()")) == schema
            asyncio.run(_prepare(settings))
            yield settings
        finally:
            asyncio.run(_run_sql(normal, f"DROP SCHEMA {schema} CASCADE"))
    get_settings.cache_clear()


async def _prepare(settings: Settings) -> None:
    engine = create_engine(settings)
    await migrate(engine)
    await seed(engine, settings)
    await engine.dispose()


@pytest.fixture
async def engine(database: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(database)
    yield engine
    await engine.dispose()
