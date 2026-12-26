from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from limits.aio.storage import MemoryStorage
from limits.aio.strategies import MovingWindowRateLimiter
from sqlalchemy.exc import DBAPIError
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from twiggy.accounts import DoorKeeper
from twiggy.api import cart, chat, eval, explore, live, me, orders, parties, search, status
from twiggy.assistant import Services, build_mcp, mcp_app
from twiggy.db import PersonGone, create_engine
from twiggy.genie import Genie
from twiggy.kitchen import Kitchen
from twiggy.live import Bell
from twiggy.orders import NoOrder, OrderRefusal
from twiggy.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = create_engine(settings)
    app.state.engine = engine
    app.state.keeper = DoorKeeper(engine, settings.web_url)
    app.state.bell = Bell(settings)
    app.state.limiter = MovingWindowRateLimiter(MemoryStorage())
    app.state.kitchen = Kitchen(engine)
    services = Services(engine, app.state.keeper, app.state.kitchen, app.state.limiter)
    mcp = build_mcp(services, settings.web_url)
    app.state.mcp = mcp_app(mcp)
    app.state.genie = Genie(engine, mcp, settings)
    await app.state.genie.start()
    try:
        # Load the menu now: a missing or damaged database stops the server from starting.
        await app.state.kitchen.open()
        async with mcp.session_manager.run():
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
app.include_router(parties.router)
app.include_router(live.router)
app.include_router(chat.router)
app.include_router(eval.router)


class McpEndpoint:
    """Hands /mcp to the MCP library, with or without a slash at the end."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        inner: ASGIApp = scope["app"].state.mcp
        await inner({**scope, "path": "/mcp", "raw_path": b"/mcp", "root_path": ""}, receive, send)


# Everyone may call this from a browser, because a browser never adds the key by itself.
mcp_endpoint = CORSMiddleware(
    McpEndpoint(),
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
    expose_headers=["Mcp-Session-Id", "WWW-Authenticate"],
)
app.router.routes += [Route("/mcp", mcp_endpoint), Route("/mcp/", mcp_endpoint)]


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
