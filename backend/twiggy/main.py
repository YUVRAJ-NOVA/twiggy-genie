from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from limits.aio.storage import MemoryStorage
from limits.aio.strategies import MovingWindowRateLimiter

from twiggy.accounts import DoorKeeper
from twiggy.api import cart, eval, explore, me, orders, search, status
from twiggy.db import PersonGone, create_engine
from twiggy.kitchen import Kitchen
from twiggy.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine(get_settings())
    app.state.engine = engine
    app.state.keeper = DoorKeeper(engine)
    app.state.limiter = MovingWindowRateLimiter(MemoryStorage())
    app.state.kitchen = Kitchen(engine)
    try:
        # Load the menu now: a missing or damaged database stops the server from starting.
        await app.state.kitchen.open()
        yield
    finally:
        await app.state.kitchen.close()
        await engine.dispose()


app = FastAPI(
    title="Twiggy Commerce API",
    version="0.1.0",
    lifespan=lifespan,
    # A map of every endpoint helps us while building, and attackers later.
    openapi_url="/openapi.json" if get_settings().environment == "development" else None,
)
app.include_router(status.router)
app.include_router(explore.router)
app.include_router(search.router)
app.include_router(me.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(eval.router)


@app.exception_handler(PersonGone)
async def person_gone(_request: Request, _problem: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Sign in first."}, 401, {"WWW-Authenticate": "Bearer"})
