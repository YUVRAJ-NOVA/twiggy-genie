"""Alembic runs this. The connection comes from twiggy.setup_db, never from a config file."""

import asyncio

from alembic import context
from sqlalchemy import Connection

from twiggy import auth_tables  # noqa: F401 - adds the sign-in tables
from twiggy.db import create_engine
from twiggy.settings import get_settings
from twiggy.tables import Base


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def connect_and_run() -> None:
    engine = create_engine(get_settings())
    async with engine.begin() as connection:
        await connection.run_sync(run)
    await engine.dispose()


given = context.config.attributes.get("connection")
if given is not None:
    run(given)
else:
    asyncio.run(connect_and_run())
