from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from limits.aio.storage import MemoryStorage
from limits.aio.strategies import MovingWindowRateLimiter
from sqlalchemy.exc import DBAPIError

from twiggy.accounts import DoorKeeper
from twiggy.api import cart, eval, explore, live, me, orders, search, status
from twiggy.db import PersonGone, create_engine
from twiggy.kitchen import Kitchen
from twiggy.live import Bell
from twiggy.orders import NoOrder, OrderRefusal
from twiggy.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine(get_settings())
    app.state.engine = engine
    app.state.keeper = DoorKeeper(engine)
    app.state.bell = Bell()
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
app.include_router(live.router)
app.include_router(eval.router)


@app.exception_handler(PersonGone)
async def person_gone(_request: Request, _problem: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Sign in first."}, 401, {"WWW-Authenticate": "Bearer"})


@app.exception_handler(DBAPIError)
async def the_database_said_no(_request: Request, problem: DBAPIError) -> JSONResponse:
    """The kitchen can start in the very moment between our check and the change."""
    if getattr(problem.orig, "sqlstate", None) != "TW001":
        raise problem
    late = OrderRefusal(reason=NoOrder.TOO_LATE, detail="The kitchen has just started.")
    return JSONResponse(late.model_dump(mode="json"), 409)
