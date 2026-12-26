"""Locks for code that does not exist yet.

Chats and groups come later. If someone adds a table or an endpoint and forgets to protect
it, these tests fail and say what is missing.
"""

import re
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db import session_scope
from twiggy.main import app

# Whoever works for a customer may read the menu. The rest is only for the sign-in library and
# the setup.
MENU = {"restaurants", "dishes"}
NOT_PERSONAL = {"policies", "alembic_version"}
SIGN_IN = {
    *("auth_users", "auth_sessions", "auth_accounts"),
    *("auth_verifications", "auth_keys", "auth_rate_limits"),
    *("auth_apps", "auth_app_resources", "auth_app_uses", "auth_app_consents"),
    *("auth_app_refresh_tokens", "auth_app_access_tokens", "auth_app_assertions"),
}

# These answer strangers. Add a path here only if it shows nothing about any person.
FOR_EVERYONE = {
    *("/health", "/api/status", "/api/plate", "/api/foods", "/api/search"),
    *("/api/eval/token", "/api/hello", "/api/menu/{id}", "/api/restaurants"),
    # Only with the secret link: a first name and a restaurant, or a seat of one's own.
    *("/api/parties/{code}/invitation", "/api/parties/{code}/guests"),
}


@pytest.mark.anyio
async def test_every_personal_table_is_locked(engine: AsyncEngine) -> None:
    async with session_scope(engine) as session:
        rows = await session.execute(
            text("""
                SELECT c.relname, c.relrowsecurity,
                       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid),
                       has_table_privilege('twiggy_user', c.oid, 'SELECT')
                         OR has_any_column_privilege('twiggy_user', c.oid, 'SELECT')
                FROM pg_class c
                WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind = 'r'
            """)
        )
        tables = {name: (locked, rules, visible) for name, locked, rules, visible in rows}
        changeable = await session.scalar(
            text("""
                SELECT array_agg(t) FROM unnest(ARRAY['restaurants', 'dishes']) t
                WHERE has_table_privilege('twiggy_user', t, 'INSERT, UPDATE, DELETE, TRUNCATE')
                   OR has_any_column_privilege('twiggy_user', t, 'INSERT, UPDATE')
                   OR has_column_privilege('twiggy_user', 'restaurants', 'description', 'SELECT')
            """)
        )
    assert changeable is None, "the menu is read-only, and the descriptions are hidden"
    assert tables.keys() >= SIGN_IN
    for name, (locked, rules, visible) in tables.items():
        if name in MENU:
            continue
        if name in NOT_PERSONAL | SIGN_IN:
            assert not visible, f"twiggy_user must not read {name}"
        else:
            assert locked, f"{name} has no row-level security"
            assert rules, f"{name} has no rule about whose rows are whose"


def _endpoints() -> list[tuple[str, str, str]]:
    """(method, path as written, path that can be called) for the whole API."""
    found = [
        (method.upper(), path, re.sub(r"{.*?}", str(uuid.uuid4()), path))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    ]
    assert len(found) > 8
    return found


def test_every_endpoint_asks_a_stranger_to_sign_in(database: None) -> None:
    with TestClient(app) as client:
        for method, path, url in _endpoints():
            refused = client.request(method, url).status_code == 401
            assert refused != (path in FOR_EVERYONE), f"{method} {path}"


def test_a_key_can_change_nothing_unless_it_is_listed_here(database: None) -> None:
    """Ordering is what a key is for. Allergies and keys never join this list."""
    order = "/api/orders/{order_id}"
    allowed = {
        *("/api/cart", "/api/cart/dishes/{dish_id}", "/api/cart/preview", "/api/orders"),
        *(f"{order}/hold", f"{order}/go-on", f"{order}/cancel"),
    }
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}
    with TestClient(app) as client:
        token = client.post("/api/eval/token", json=profile).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        for method, path, url in _endpoints():
            if method == "GET" or path in FOR_EVERYONE | allowed:
                continue
            answer = client.request(method, url, headers=headers, json={})
            assert answer.status_code == 403, f"{method} {path}"
