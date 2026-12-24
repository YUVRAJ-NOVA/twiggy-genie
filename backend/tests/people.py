"""People for the tests: signed up on the website, or holding a key."""

import secrets
import time
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import BACKEND, WEBSITE
from twiggy.auth_tables import auth_users
from twiggy.db import session_scope

Pass = Callable[..., str]
Mine = tuple[httpx.AsyncClient, dict[str, str]]
KID = "test-key"
SIGNING_KEY = Ed25519PrivateKey.generate()


async def sign_up(engine: AsyncEngine) -> str:
    """Does what the website does on sign-up."""
    auth_id = secrets.token_hex(8)
    async with session_scope(engine) as session:
        await session.execute(
            insert(auth_users).values(
                id=auth_id, name="Asha", email=f"{auth_id}@example.com", email_verified=False
            )
        )
    return auth_id


def make_pass(auth_id: str, key: Any = SIGNING_KEY, alg: str = "EdDSA", **change: Any) -> str:
    now = int(time.time())
    claims = {"sub": auth_id, "iss": WEBSITE, "aud": BACKEND, "iat": now, "exp": now + 300}
    kid = change.pop("kid", KID)
    claims = {k: v for k, v in {**claims, **change}.items() if v is not None}
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_user(client: httpx.AsyncClient, **profile: Any) -> str:
    body = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500, **profile}
    answer = await client.post("/api/eval/token", json=body)
    assert answer.status_code == 200, answer.text
    token: str = answer.json()["token"]
    return token


test_user.__test__ = False  # type: ignore[attr-defined]
