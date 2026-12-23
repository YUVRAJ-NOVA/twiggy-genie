from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from twiggy.api import explore, status
from twiggy.db import create_engine
from twiggy.kitchen import Kitchen
from twiggy.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine(get_settings())
    try:
        app.state.kitchen = Kitchen(engine)
        # Load the menu now: a missing or damaged database stops the server from starting.
        await app.state.kitchen.menu()
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Twiggy Commerce API", version="0.1.0", lifespan=lifespan)
app.include_router(status.router)
app.include_router(explore.router)
