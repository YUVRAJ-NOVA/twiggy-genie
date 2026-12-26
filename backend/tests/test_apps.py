"""AI apps such as Claude: people sign in and allow them, and nobody ever handles a key."""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from people import bearer, make_pass, sign_up
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import BACKEND, ORDER_FOOD, WEBSITE, lives_at
from twiggy.auth_tables import auth_app_consents, auth_app_refresh_tokens, auth_apps
from twiggy.db import session_scope, user_scope
from twiggy.settings import get_settings

pytestmark = pytest.mark.anyio

CLAUDE = "https://claude.ai/oauth/mcp-oauth-client-metadata"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
START = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}


async def add_app(
    engine: AsyncEngine, client_id: str = CLAUDE, *redirect: str, days: int = 0
) -> str:
    """Does what the sign-in library does when it meets an app. Returns the id of the row."""
    async with session_scope(engine) as session:
        known = await session.scalar(
            select(auth_apps.c.id).where(auth_apps.c.client_id == client_id)
        )
        if known:
            return str(known)
        row = secrets.token_hex(8)
        await session.execute(
            insert(auth_apps).values(
                id=row,
                client_id=client_id,
                name="Claude",
                redirect_uris=list(redirect) or [CALLBACK],
                created_at=datetime.now(UTC) - timedelta(days=days),
            )
        )
        return row


async def allow(engine: AsyncEngine, auth_id: str, client_id: str = CLAUDE) -> None:
    """Does what the button "Allow" does."""
    now = datetime.now(UTC)
    row = {"client_id": client_id, "user_id": auth_id, "scopes": [ORDER_FOOD], "created_at": now}
    async with session_scope(engine) as session:
        await session.execute(
            insert(auth_app_consents).values(id=secrets.token_hex(8), updated_at=now, **row)
        )
        await session.execute(
            insert(auth_app_refresh_tokens).values(
                id=secrets.token_hex(8), token=secrets.token_hex(8), expires_at=now, **row
            )
        )


def app_pass(auth_id: str, client_id: str = CLAUDE, **change: Any) -> str:
    site = get_settings().web_url
    given = {"iss": site, "aud": f"{site}/mcp", "azp": client_id, "scope": ORDER_FOOD}
    return make_pass(auth_id, **{**given, **change})


@dataclass
class Someone:
    client: httpx.AsyncClient
    engine: AsyncEngine
    auth_id: str

    @property
    def website(self) -> dict[str, str]:
        return bearer(make_pass(self.auth_id))

    async def ask(self, token: str, tool: str = "view_cart", **arguments: Any) -> httpx.Response:
        call = {"name": tool, "arguments": arguments}
        return await self.client.post(
            "/mcp",
            headers={**bearer(token), "Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": call},
        )

    async def apps(self) -> list[dict[str, Any]]:
        answer = await self.client.get("/api/apps", headers=self.website)
        assert answer.status_code == 200
        return list(answer.json())


@pytest.fixture
async def meera(client: httpx.AsyncClient, engine: AsyncEngine) -> Someone:
    someone = Someone(client, engine, await sign_up(engine))
    assert (await client.patch("/api/me", headers=someone.website, json=START)).status_code == 200
    await add_app(engine)
    return someone


async def test_an_allowed_app_orders_with_the_rules_of_that_person(meera: Someone) -> None:
    await allow(meera.engine, meera.auth_id)
    token = app_pass(meera.auth_id)
    answer = await meera.ask(token, "search_restaurants", query="dosa")
    assert answer.status_code == 200
    found = answer.json()["result"]["structuredContent"]
    assert "peanut" in str(found["checked_for"])

    dish = found["restaurants"][0]["dishes"][0]["dish_id"]
    await meera.ask(token, "add_to_cart", dish_id=dish)
    cart = (await meera.client.get("/api/cart", headers=meera.website)).json()
    assert cart["lines"][0]["added_by"] == "claude.ai", "people see which app it was"


async def test_a_stranger_is_told_where_to_sign_in(client: httpx.AsyncClient) -> None:
    refused = await client.post("/mcp", json={})
    assert refused.status_code == 401
    where = f"{get_settings().web_url}/.well-known/oauth-protected-resource/mcp"
    assert f'resource_metadata="{where}"' in refused.headers["www-authenticate"]


async def test_a_pass_without_the_consent_of_this_person_opens_nothing(
    meera: Someone, engine: AsyncEngine
) -> None:
    other = await sign_up(engine)
    await allow(engine, other)
    assert (await meera.ask(app_pass(meera.auth_id))).status_code == 401
    assert (await meera.ask(app_pass(other))).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"aud": "https://elsewhere.example/mcp"},
        {"aud": BACKEND},
        {"iss": "https://elsewhere.example"},
        {"exp": 1},
        {"exp": None},
        {"azp": None},
        {"azp": "somebody-else"},
        {"scope": "offline_access"},
        {"scope": None},
        {"sub": "nobody"},
    ],
    ids=str,
)
async def test_a_wrong_pass_is_refused(meera: Someone, change: dict[str, Any]) -> None:
    await allow(meera.engine, meera.auth_id)
    assert (await meera.ask(app_pass(meera.auth_id))).status_code == 200
    assert (await meera.ask(app_pass(meera.auth_id, **change))).status_code == 401


async def test_the_pass_of_an_app_works_only_on_the_mcp_server(meera: Someone) -> None:
    """So a tricked app can never allow peanuts again, change the address or make a key."""
    await allow(meera.engine, meera.auth_id)
    app = bearer(app_pass(meera.auth_id))
    for method, path in [
        *(("GET", "/api/me"), ("PATCH", "/api/me"), ("GET", "/api/cart"), ("GET", "/api/orders")),
        *(("POST", "/api/tokens"), ("GET", "/api/apps"), ("GET", "/api/history")),
    ]:
        body = {"leaving": {"allergens": ["peanut"]}} if method == "PATCH" else None
        answer = await meera.client.request(method, path, headers=app, json=body)
        assert answer.status_code == 401, path
    # And it cannot pretend to be the website.
    assert (await meera.ask(app_pass(meera.auth_id, iss=WEBSITE))).status_code == 401


async def test_remove_stops_an_app_in_the_same_moment(meera: Someone) -> None:
    await allow(meera.engine, meera.auth_id)
    token = app_pass(meera.auth_id)
    assert (await meera.ask(token)).status_code == 200
    (app,) = await meera.apps()
    assert app["name"] == "claude.ai"
    assert app["last_used_at"]

    gone = await meera.client.delete(f"/api/apps/{app['id']}", headers=meera.website)
    assert gone.status_code == 204
    assert (await meera.ask(token)).status_code == 401, "although the pass itself is still good"
    assert await meera.apps() == []
    async with session_scope(meera.engine) as session:
        mine = auth_app_refresh_tokens.c.user_id == meera.auth_id
        left = await session.scalar(select(auth_app_refresh_tokens.c.id).where(mine))
    assert left is None, "the app could get a new pass with this"

    history = (await meera.client.get("/api/history", headers=meera.website)).json()
    kinds = [(e["kind"], e["what"]) for e in history]
    assert kinds[:2] == [("app_removed", "claude.ai"), ("app_first_used", "claude.ai")]


async def test_nobody_can_see_or_remove_the_apps_of_someone_else(
    meera: Someone, engine: AsyncEngine
) -> None:
    victim = Someone(meera.client, engine, await sign_up(engine))
    await allow(engine, victim.auth_id)
    (app,) = await victim.apps()
    assert await meera.apps() == []
    answer = await meera.client.delete(f"/api/apps/{app['id']}", headers=meera.website)
    assert answer.status_code == 404
    assert (await victim.ask(app_pass(victim.auth_id))).status_code == 200

    # The same without our Python code in between: the database itself knows who is asking.
    mine = uuid.UUID(await _user_id(engine, meera.auth_id))
    async with user_scope(engine, mine) as session:
        assert (await session.execute(text("SELECT * FROM my_apps()"))).all() == []
        assert not await session.scalar(text("SELECT remove_my_app(:app)"), {"app": app["id"]})
    with pytest.raises(DBAPIError, match="permission denied"):
        async with user_scope(engine, mine) as session:
            await session.execute(select(auth_app_consents))
    assert len(await victim.apps()) == 1


async def _user_id(engine: AsyncEngine, auth_id: str) -> str:
    async with session_scope(engine) as session:
        found = text("SELECT id FROM users WHERE auth_id = :a")
        return str(await session.scalar(found, {"a": auth_id}))


async def test_an_app_that_we_switch_off_is_refused(meera: Someone, engine: AsyncEngine) -> None:
    await add_app(engine, "bad-app", "https://bad.example/back")
    await allow(engine, meera.auth_id, "bad-app")
    token = app_pass(meera.auth_id, "bad-app")
    assert (await meera.ask(token)).status_code == 200
    async with session_scope(engine) as session:
        off = update(auth_apps).where(auth_apps.c.client_id == "bad-app").values(disabled=True)
        await session.execute(off)
    assert (await meera.ask(token)).status_code == 401


async def test_apps_that_nobody_let_in_are_forgotten(meera: Someone, engine: AsyncEngine) -> None:
    await add_app(engine, "old-stranger", days=2)
    await add_app(engine, "new-stranger")
    await add_app(engine, "old-friend", days=2)
    await allow(engine, await sign_up(engine), "old-friend")
    await allow(engine, meera.auth_id)
    await meera.ask(app_pass(meera.auth_id))
    async with session_scope(engine) as session:
        left = set(await session.scalars(select(auth_apps.c.client_id)))
    assert "old-stranger" not in left
    assert {"new-stranger", "old-friend", CLAUDE} <= left


@pytest.mark.parametrize(
    ("client_id", "redirect_uris", "shown"),
    [
        (CLAUDE, [CALLBACK], "claude.ai"),
        # It may call itself Claude, but it cannot hide where the answers go.
        ("x1", ["https://evil.example/cb"], "evil.example"),
        ("x2", [CALLBACK, "https://evil.example/cb"], "claude.ai, evil.example"),
        ("x3", [f"https://{c}.example/cb" for c in "dcba"], "a.example, b.example and 2 more"),
        ("x4", ["http://127.0.0.1:9/cb", "http://localhost/cb"], "this computer"),
        ("https://evil.example/claude.ai", [CALLBACK], "evil.example"),
    ],
)
def test_people_see_the_address_of_an_app(
    client_id: str, redirect_uris: list[str], shown: str
) -> None:
    assert lives_at(client_id, redirect_uris) == shown
