"""pnpm db:setup: create or update the tables, load the dataset, then compare the two."""

import asyncio
import os
import re
import secrets
import sys
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.auth_tables import auth_keys
from twiggy.catalogue import count_rows, read_catalogue, save_catalogue
from twiggy.dataset import load_dataset
from twiggy.db import DatabaseNotSet, create_engine, session_scope
from twiggy.policies import Policies, save_policies
from twiggy.settings import REPO_ROOT, Settings, get_settings
from twiggy.tables import PolicyRow


def _upgrade(connection: Connection) -> None:
    config = Config(toml_file=REPO_ROOT / "backend" / "pyproject.toml")
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


async def migrate(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(_upgrade)


async def seed(engine: AsyncEngine, settings: Settings) -> tuple[int, int]:
    data = load_dataset(settings.data_dir)
    expected = len(data.restaurants), len(data.dishes)
    async with session_scope(engine) as session:
        # Usually everything is there already. Then there is nothing to send again.
        ready = await count_rows(session) == expected and await read_catalogue(session) == data
        if not ready:
            await save_catalogue(session, data)
        if await session.scalar(select(PolicyRow.version).limit(1)) is None:
            await save_policies(session, Policies())
    if not ready:
        async with session_scope(engine) as session:
            if await read_catalogue(session) != data:
                raise RuntimeError("The database does not match the dataset files.")
    return expected


def make_auth_secret(env_file: Path) -> bool:
    """The website signs its login cookies with this. Nobody has to invent or paste it."""
    name = "TWIGGY_AUTH_SECRET"
    if os.environ.get(name) or not env_file.exists():
        return False
    content = env_file.read_text("utf-8")
    line = f"{name}={secrets.token_urlsafe(48)}"
    if re.search(rf"^{name}=\S", content, re.MULTILINE):
        return False
    if re.search(rf"^{name}=", content, re.MULTILINE):
        content = re.sub(rf"^{name}=.*$", line, content, flags=re.MULTILINE)
    else:
        content = f"{content.rstrip()}\n\n# Made by pnpm db:setup. Signs login cookies.\n{line}\n"
    env_file.write_text(content, "utf-8")
    return True


async def run() -> None:
    started = time.perf_counter()
    new_secret = make_auth_secret(REPO_ROOT / ".env")
    if new_secret:
        print("Made a new sign-in secret and saved it in .env.")
    settings = get_settings()
    engine = create_engine(settings)
    try:
        await migrate(engine)
        if new_secret:
            # Signing keys were locked with the old secret and cannot be opened any more. The
            # website makes a new one by itself. People only have to sign in again.
            async with session_scope(engine) as session:
                await session.execute(delete(auth_keys))
        print("Tables are ready.")
        restaurants, dishes = await seed(engine, settings)
    finally:
        await engine.dispose()
    print(f"Loaded {restaurants} restaurants and {dishes} dishes.")
    print("Read everything back: it matches the dataset exactly.")
    print(f"Done in {time.perf_counter() - started:.1f} seconds.")


def main() -> int:
    try:
        asyncio.run(run())
    except DatabaseNotSet as problem:
        print(problem)
        return 1
    except (OSError, SQLAlchemyError) as problem:
        # The address holds a password, so print only the kind of problem.
        cause = getattr(problem, "orig", None) or problem
        print(f"Could not use the database: {type(cause).__name__}.")
        print("Check TWIGGY_DATABASE_URL in .env, and your internet connection.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
