"""Database tests start their own small Postgres on this computer and throw it away afterwards.

A test asks the database hundreds of small questions. Over the internet every one of them waits
for the way to Singapore and back, which once made a run take 36 minutes.

- `pnpm check` uses the local Postgres.
- `pnpm check:neon` runs the tests that depend on how Neon behaves against the real database.
- With TWIGGY_DATABASE_URL set in the environment (GitHub does this), that server is used.

In every case the tests work in a temporary schema, so real data stays untouched.
"""

import asyncio
import json
import os
import secrets
import shutil
import tempfile
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx2 as httpx
import jwt
import pixeltable_pgserver
import pytest
from people import KID, SIGNING_KEY, make_pass, sign_up, test_user
from shopping import Shopper
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.auth_tables import auth_keys
from twiggy.db import create_engine, session_scope
from twiggy.main import app
from twiggy.settings import Settings, get_settings
from twiggy.setup_db import migrate, seed

URL = "TWIGGY_DATABASE_URL"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--neon", action="store_true", help="use the database from .env")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _run_sql(settings: Settings, *statements: str) -> object:
    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            for statement in statements:
                result = await connection.execute(text(statement))
            return result.scalar() if result.returns_rows else None
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def database_server(request: pytest.FixtureRequest) -> Iterator[None]:
    if request.config.getoption("--neon") or os.environ.get(URL):
        yield
        return
    folder = Path(tempfile.mkdtemp(prefix="twiggy-test-"))
    try:
        server = pixeltable_pgserver.get_server(folder / "db", cleanup_mode="stop")
    except Exception as problem:
        pytest.exit(f"Could not start the test database: {problem!r}. Send this line to Claude.", 1)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(URL, server.get_uri())
        get_settings.cache_clear()
        asyncio.run(
            _run_sql(
                get_settings(),
                # Nothing here is worth saving, so do not wait for the disk.
                "ALTER SYSTEM SET fsync = off",
                "ALTER SYSTEM SET synchronous_commit = off",
                "SELECT pg_reload_conf()",
                # The same powers as Neon's login: no superuser, but it ignores row locks.
                "CREATE ROLE owner LOGIN CREATEROLE CREATEDB BYPASSRLS",
                "ALTER DATABASE postgres OWNER TO owner",
            )
        )
        patch.setenv(URL, server.get_uri().replace("//postgres:", "//owner:", 1))
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()
    server.cleanup()
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(scope="session")
def database(database_server: None) -> Iterator[Settings]:
    normal = get_settings()
    schema = f"test_{secrets.token_hex(6)}"
    asyncio.run(_run_sql(normal, f"CREATE SCHEMA {schema}"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TWIGGY_DATABASE_SCHEMA", schema)
        # Tests never ask the internet. test_weather.py brings its own sky.
        patch.setenv("TWIGGY_WEATHER_URL", "")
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


@pytest.fixture
async def client(engine: AsyncEngine) -> AsyncIterator[httpx.AsyncClient]:
    public = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(SIGNING_KEY.public_key()))
    async with session_scope(engine) as session:
        if await session.scalar(select(auth_keys.c.id).where(auth_keys.c.id == KID)) is None:
            await session.execute(
                insert(auth_keys).values(
                    id=KID,
                    public_key=json.dumps(public),
                    private_key="not here",
                    created_at=datetime.now(UTC),
                )
            )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.fixture
async def ravi(client: httpx.AsyncClient) -> Shopper:
    """Vegetarian, no allergies, Pune, budget 500."""
    return Shopper(client, await test_user(client))


@pytest.fixture
async def asha(client: httpx.AsyncClient, engine: AsyncEngine) -> Shopper:
    """The same, but signed in on the website, so the profile can change."""
    shopper = Shopper(client, make_pass(await sign_up(engine)))
    start = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}
    assert (await client.patch("/api/me", headers=shopper.headers, json=start)).status_code == 200
    return shopper
