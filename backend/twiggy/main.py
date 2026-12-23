from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from twiggy.api import explore, search, status
from twiggy.db import create_engine
from twiggy.kitchen import Kitchen
from twiggy.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine(get_settings())
    app.state.kitchen = Kitchen(engine)
    try:
        # Load the menu now: a missing or damaged database stops the server from starting.
        await app.state.kitchen.open()
        yield
    finally:
        await app.state.kitchen.close()
        await engine.dispose()


app = FastAPI(title="Twiggy Commerce API", version="0.1.0", lifespan=lifespan)
app.include_router(status.router)
app.include_router(explore.router)
app.include_router(search.router)
