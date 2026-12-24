import asyncio
import time

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy import setup_db
from twiggy.catalogue import count_rows, read_catalogue
from twiggy.dataset import load_dataset
from twiggy.db import clean_url, create_engine, quick_look, session_scope
from twiggy.kitchen import Kitchen
from twiggy.policies import Policies, PoliciesMissing, current_policies, save_policies
from twiggy.safety import Diet
from twiggy.settings import Settings, get_settings
from twiggy.tables import Base, RestaurantRow

pytestmark = pytest.mark.anyio


async def test_loading_twice_changes_nothing(engine: AsyncEngine, database: Settings) -> None:
    await setup_db.migrate(engine)
    await setup_db.seed(engine, database)
    async with session_scope(engine) as session:
        assert await count_rows(session) == (120, 3000)
        assert await session.scalar(text("SELECT count(*) FROM policies")) == 1


async def test_loading_repairs_a_changed_menu(engine: AsyncEngine, database: Settings) -> None:
    async with session_scope(engine) as session:
        await session.execute(text("UPDATE dishes SET price = price + 1 WHERE id = 'D0001'"))
        assert await read_catalogue(session) != load_dataset(database.data_dir)
    await setup_db.seed(engine, database)
    async with session_scope(engine) as session:
        assert await read_catalogue(session) == load_dataset(database.data_dir)


async def test_migrations_match_the_tables_in_code(engine: AsyncEngine) -> None:
    def differences(connection: Connection) -> list[object]:
        return list(compare_metadata(MigrationContext.configure(connection), Base.metadata))

    async with engine.connect() as connection:
        assert await connection.run_sync(differences) == []


@pytest.mark.parametrize(
    "damage",
    [
        "allergens = '{mystery}'",
        "allergens = NULL",
        "veg_type = 'veg', allergens = '{egg}'",
        "veg_type = 'nonveg', jain_friendly = true",
        "price = 0",
        "restaurant_id = 'R999'",
    ],
)
async def test_postgres_itself_refuses_unsafe_dishes(engine: AsyncEngine, damage: str) -> None:
    with pytest.raises(IntegrityError):
        async with session_scope(engine) as session:
            await session.execute(text(f"UPDATE dishes SET {damage} WHERE id = 'D0001'"))  # noqa: S608


async def test_newest_policy_wins_and_no_policy_means_no_sales(engine: AsyncEngine) -> None:
    with pytest.raises(PoliciesMissing):  # Raising also rolls everything back.
        async with session_scope(engine) as session:
            await save_policies(session, Policies(ask_again_above=1500))
            assert (await current_policies(session)).ask_again_above == 1500
            await session.execute(text("DELETE FROM policies"))
            await current_policies(session)


async def test_a_restaurant_that_closes_leaves_the_plate(engine: AsyncEngine) -> None:
    kitchen = Kitchen(engine, fresh_seconds=0, too_old_seconds=0)

    async def restaurants() -> set[str]:
        plate = (await kitchen.open()).explorer.plate(
            city="Pune", diet=Diet.NONVEG, avoid=[], spice=None, count=12, seed=3
        )
        return {d.restaurant for d in plate.dishes}

    async def set_open(name: str, is_open: bool) -> None:
        async with session_scope(engine) as session:
            await session.execute(
                update(RestaurantRow).where(RestaurantRow.name == name).values(is_open=is_open)
            )

    closing = min(await restaurants())
    await set_open(closing, False)
    try:
        assert closing not in await restaurants()
    finally:
        await set_open(closing, True)


async def test_refreshing_the_menu_never_makes_anyone_wait(engine: AsyncEngine) -> None:
    kitchen = Kitchen(engine, fresh_seconds=0)
    first = await kitchen.open()
    # The old copy is served at once while a new one loads behind the scenes.
    assert await kitchen.open() is first
    while (newer := await kitchen.open()) is first:
        await asyncio.sleep(0.01)
    assert newer.menu.dataset == first.menu.dataset
    await kitchen.close()


async def test_a_short_database_outage_does_not_stop_the_search(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    kitchen = Kitchen(engine, fresh_seconds=0)
    first = await kitchen.open()

    async def broken() -> None:
        raise ConnectionError

    monkeypatch.setattr(kitchen, "_load", broken)
    for _ in range(3):
        assert await kitchen.open() is first
        await asyncio.sleep(0)
    monkeypatch.setattr(kitchen, "_too_old_seconds", 0)
    with pytest.raises(ConnectionError):
        await kitchen.open()


@pytest.mark.parametrize(
    ("given", "host", "tls"),
    [
        (
            "postgresql://u:p%40ss@ep-a-1-pooler.ap-southeast-1.aws.neon.tech/db"
            "?sslmode=require&channel_binding=require",
            "ep-a-1.ap-southeast-1.aws.neon.tech",
            True,
        ),
        ("  'postgres://u:p%40ss@ep-a-1.x.aws.neon.tech/db' ", "ep-a-1.x.aws.neon.tech", True),
        ("postgresql://u:p%40ss@127.0.0.1:5432/db", "127.0.0.1", False),
    ],
)
async def test_accepts_the_address_as_neon_shows_it(given: str, host: str, tls: bool) -> None:
    url, use_tls = clean_url(given)
    assert (url.host, url.password, url.database, use_tls) == (host, "p@ss", "db", tls)
    assert url.drivername == "postgresql+asyncpg"
    assert not url.query


@pytest.mark.parametrize("address", ["postgresql://me:hunter2@127.0.0.1:1/db", "", "hunter2"])
def test_setup_explains_problems_without_showing_the_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], address: str
) -> None:
    monkeypatch.setenv("TWIGGY_DATABASE_URL", address)
    get_settings.cache_clear()
    try:
        assert setup_db.main() == 1
    finally:
        get_settings.cache_clear()
    output = "".join(capsys.readouterr())
    assert "TWIGGY_DATABASE_URL" in output
    assert "hunter2" not in output


async def test_a_connection_that_died_while_resting_is_replaced(
    database: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neon drops connections when it falls asleep. The next customer must not notice."""
    engine = create_engine(database)
    async with session_scope(engine) as session:
        asleep = await session.scalar(text("SELECT pg_backend_pid()"))
    other = create_engine(database)
    async with session_scope(other) as session:
        await session.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": asleep})
    clock = time.monotonic
    monkeypatch.setattr("twiggy.db.time.monotonic", lambda: clock() + 60)
    async with session_scope(engine) as session:
        assert await session.scalar(text("SELECT pg_backend_pid()")) != asleep
    monkeypatch.undo()
    await engine.dispose()
    await other.dispose()


async def test_one_question_leaves_no_transaction_open(engine: AsyncEngine) -> None:
    async with quick_look(engine) as look:
        assert await look.scalar(text("SELECT pg_current_xact_id_if_assigned()")) is None
    async with session_scope(engine) as session:
        await session.execute(text("CREATE TEMP TABLE half_done (n int) ON COMMIT DROP"))
        await session.execute(text("INSERT INTO half_done VALUES (1)"))
        # Fails if the "no transaction" setting leaked: the table would be gone already.
        assert await session.scalar(text("SELECT count(*) FROM half_done")) == 1
