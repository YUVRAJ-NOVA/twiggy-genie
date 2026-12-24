"""One person must never see, change or act for another. These tests try to break that."""

import asyncio
import base64
import json
import secrets
import time
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2 as httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import BACKEND, WEBSITE, Door, Person, read_profile
from twiggy.auth_tables import auth_keys, auth_users
from twiggy.db import session_scope, user_scope
from twiggy.main import app
from twiggy.setup_db import make_auth_secret
from twiggy.tables import UserRow, UserTokenRow

pytestmark = pytest.mark.anyio

Pass = Callable[..., str]
KID = "test-key"
SIGNING_KEY = Ed25519PrivateKey.generate()


@pytest.fixture
async def client(engine: AsyncEngine) -> AsyncIterator[httpx.AsyncClient]:
    public = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(SIGNING_KEY.public_key()))
    async with session_scope(engine) as session:
        if await session.scalar(select(auth_keys.c.id).where(auth_keys.c.id == KID)) is None:
            await session.execute(
                insert(auth_keys).values(
                    id=KID,
                    public_key=json.dumps(public),
                    private_key="not here",
                    created_at=datetime.now(UTC),
                )
            )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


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


# ---------- the contest's endpoint ----------


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
async def test_the_contract_in_the_brief(client: httpx.AsyncClient, diet: str) -> None:
    body = {"diet": diet, "allergens": ["peanut", "tree_nut"], "city": "Bengaluru", "budget": 500}
    answer = await client.post("/api/eval/token", json=body)
    assert answer.status_code == 200
    assert list(answer.json()) == ["token"]
    me = (await client.get("/api/me", headers=bearer(answer.json()["token"]))).json()
    assert {k: me[k] for k in body} == body


async def test_every_call_makes_a_fresh_user(client: httpx.AsyncClient) -> None:
    assert await test_user(client) != await test_user(client)


@pytest.mark.parametrize(
    ("sent", "field", "stored"),
    [
        ({"diet": "Non-Veg"}, "diet", "nonveg"),
        ({"diet": "Vegetarian"}, "diet", "veg"),
        ({"allergens": ["Peanuts", "tree nuts"]}, "allergens", ["peanut", "tree_nut"]),
        ({"allergens": ["milk"]}, "allergens", ["dairy"]),
        ({"allergens": ["nuts"]}, "allergens", ["peanut", "tree_nut"]),
        ({"allergens": None}, "allergens", []),
        ({"city": "bangalore"}, "city", "Bengaluru"),
        ({"city": None}, "city", None),
        ({"budget": None}, "budget", None),
        ({"budget": 499.0}, "budget", 499),
        ({"extra": "ignored"}, "budget", 500),
    ],
)
async def test_harmless_differences_are_accepted(
    client: httpx.AsyncClient, sent: dict[str, Any], field: str, stored: object
) -> None:
    me = await client.get("/api/me", headers=bearer(await test_user(client, **sent)))
    assert me.json()[field] == stored


@pytest.mark.parametrize(
    "sent",
    [
        {"allergens": ["sesame"]},  # The dataset has no label for it, so we cannot promise it.
        {"allergens": ["peanut", 7]},
        {"diet": "keto"},
        {"diet": None},
        {"city": "Atlantis"},
        {"budget": 0},
        {"budget": "lots"},
    ],
)
async def test_a_profile_we_cannot_honour_is_refused(
    client: httpx.AsyncClient, sent: dict[str, Any]
) -> None:
    body = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500, **sent}
    assert (await client.post("/api/eval/token", json=body)).status_code == 422


# ---------- getting in ----------


async def test_a_website_pass_opens_your_own_profile(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    mine = bearer(make_pass(await sign_up(engine)))
    me = (await client.get("/api/me", headers=mine)).json()
    # A new person has not been asked yet. That is not the same as "no allergies".
    assert (me["diet"], me["allergens"]) == (None, None)
    change = {"diet": "jain", "allergens": ["soy", "egg"], "city": "Delhi", "budget": 700}
    assert (await client.patch("/api/me", headers=mine, json=change)).status_code == 200
    me = (await client.get("/api/me", headers=mine)).json()
    assert {k: me[k] for k in change} == {**change, "allergens": ["egg", "soy"]}


def _unsigned(auth_id: str) -> str:
    def part(data: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    claims = jwt.decode(make_pass(auth_id), options={"verify_signature": False})
    return f"{part({'alg': 'none', 'kid': KID})}.{part(claims)}."


FORGERIES: dict[str, Pass] = {
    "nothing": lambda _: "",
    "nonsense": lambda _: "hello",
    "made-up key": lambda _: "twg_" + "a" * 43,
    "unsigned": _unsigned,
    "signed by a stranger": lambda a: make_pass(a, key=Ed25519PrivateKey.generate()),
    "public key used as a password": lambda a: make_pass(
        a, key=SIGNING_KEY.public_key().public_bytes_raw().ljust(32), alg="HS256"
    ),
    "unknown key id": lambda a: make_pass(a, kid="other"),
    "too old": lambda a: make_pass(a, exp=int(time.time()) - 60),
    "never ends": lambda a: make_pass(a, exp=None),
    "made for another app": lambda a: make_pass(a, aud="someone-else"),
    "made by another site": lambda a: make_pass(a, iss="evil"),
    "a person who does not exist": lambda _: make_pass("nobody"),
}


@pytest.mark.parametrize("trick", FORGERIES)
async def test_forged_passes_are_refused(
    client: httpx.AsyncClient, engine: AsyncEngine, trick: str
) -> None:
    forged = FORGERIES[trick](await sign_up(engine))
    answer = await client.get("/api/me", headers=bearer(forged))
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == "Bearer"
    assert (await client.get("/api/me")).json() == answer.json()


async def test_a_key_ends_when_it_expires_or_is_removed(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    mine = bearer(make_pass(await sign_up(engine)))
    made = (await client.post("/api/tokens", headers=mine, json={"name": "Claude"})).json()
    key = bearer(made["token"])
    assert (await client.get("/api/me", headers=key)).status_code == 200

    async def set_end(end: datetime) -> None:
        async with session_scope(engine) as session:
            await session.execute(
                update(UserTokenRow)
                .where(UserTokenRow.id == uuid.UUID(made["id"]))
                .values(expires_at=end)
            )

    await set_end(datetime.now(UTC) - timedelta(seconds=1))
    assert (await client.get("/api/me", headers=key)).status_code == 401
    await set_end(datetime.now(UTC) + timedelta(days=1))
    assert (await client.get("/api/me", headers=key)).status_code == 200
    assert (await client.delete(f"/api/tokens/{made['id']}", headers=mine)).status_code == 204
    assert (await client.get("/api/me", headers=key)).status_code == 401


async def test_a_key_is_shown_once_and_stored_only_as_a_hash(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    mine = bearer(make_pass(await sign_up(engine)))
    made = (await client.post("/api/tokens", headers=mine, json={"name": "Claude"})).json()
    listed = await client.get("/api/tokens", headers=mine)
    assert made["token"] not in listed.text
    assert listed.json()[0]["ending"] == made["token"][-4:]
    async with session_scope(engine) as session:
        rows = await session.execute(text("SELECT t::text FROM user_tokens t"))
        assert made["token"] not in str(rows.all())


# ---------- an AI assistant holds only a key ----------


async def test_a_key_cannot_change_allergies_or_make_more_keys(client: httpx.AsyncClient) -> None:
    key = bearer(await test_user(client, allergens=["peanut"]))
    tries = [
        client.patch("/api/me", headers=key, json={"allergens": []}),
        client.get("/api/tokens", headers=key),
        client.post("/api/tokens", headers=key, json={"name": "more"}),
        client.delete(f"/api/tokens/{uuid.uuid4()}", headers=key),
    ]
    assert [(await t).status_code for t in tries] == [403] * 4
    assert (await client.get("/api/me", headers=key)).json()["allergens"] == ["peanut"]


# ---------- two people ----------


async def test_nobody_can_use_someone_elses_key(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    asha = bearer(make_pass(await sign_up(engine)))
    ravi = bearer(make_pass(await sign_up(engine)))
    made = (await client.post("/api/tokens", headers=asha, json={"name": "Claude"})).json()
    assert (await client.get("/api/tokens", headers=ravi)).json() == []
    stolen = await client.delete(f"/api/tokens/{made['id']}", headers=ravi)
    missing = await client.delete(f"/api/tokens/{uuid.uuid4()}", headers=ravi)
    assert stolen.status_code == missing.status_code == 404
    assert stolen.json() == missing.json()
    assert len((await client.get("/api/tokens", headers=asha)).json()) == 1


async def two_people(engine: AsyncEngine) -> tuple[uuid.UUID, uuid.UUID]:
    async with session_scope(engine) as session:
        made = await session.scalars(
            insert(UserRow).returning(UserRow.id), [{"diet": "veg"}, {"diet": "nonveg"}]
        )
        asha, ravi = made.all()
        await session.execute(
            insert(UserTokenRow),
            [
                {"user_id": u, "name": "x", "hash": secrets.token_hex(), "ending": "xxxx"}
                for u in (asha, ravi)
            ],
        )
    return asha, ravi


async def test_postgres_hides_other_people_even_if_our_code_forgets(engine: AsyncEngine) -> None:
    """These queries have no WHERE, as if a programmer made a mistake."""
    asha, ravi = await two_people(engine)
    async with user_scope(engine, asha) as session:
        assert (await session.scalars(text("SELECT id FROM users"))).all() == [asha]
        assert (await session.scalars(text("SELECT user_id FROM user_tokens"))).all() == [asha]
        await session.execute(text("UPDATE users SET diet = 'jain'"))
        await session.execute(text("DELETE FROM user_tokens"))
    assert (await read_profile(engine, Person(ravi, Door.WEBSITE))).diet == "nonveg"
    async with session_scope(engine) as session:
        left = await session.scalars(select(UserTokenRow.user_id))
        assert ravi in (owners := left.all())
        assert asha not in owners


@pytest.mark.parametrize(
    "attack",
    [
        "INSERT INTO user_tokens (user_id, name, hash, ending) VALUES (:ravi, 'x', 'y', 'z')",
        "UPDATE user_tokens SET user_id = :ravi",
        "UPDATE users SET id = :ravi",
        "UPDATE users SET delete_after = now() + interval '9 years'",
        "SELECT hash FROM user_tokens",
        "SELECT * FROM auth_users",
        "SELECT * FROM auth_sessions",
        "SELECT private_key FROM auth_keys",
        "UPDATE dishes SET price = 1",
        "INSERT INTO user_places (user_id, city) VALUES (:ravi, 'Pune')",
        "UPDATE user_places SET user_id = :ravi",
        "INSERT INTO user_events (user_id, kind, what, by) VALUES (:ravi, 'x', 'y', 'z')",
        "INSERT INTO user_events (user_id, at, kind, what, by) VALUES (:asha, now(), '', '', '')",
        "UPDATE user_events SET what = 'nothing happened'",
        "DELETE FROM user_events",
        "INSERT INTO policies (version, rules) VALUES (99, '{}')",
    ],
)
async def test_postgres_refuses_attacks_from_inside(engine: AsyncEngine, attack: str) -> None:
    asha, ravi = await two_people(engine)
    with pytest.raises(DBAPIError, match=r"permission denied|row-level security"):
        async with user_scope(engine, asha) as session:
            await session.execute(
                text(attack),
                {n: p for n, p in {"ravi": ravi, "asha": asha}.items() if f":{n}" in attack},
            )


async def test_connections_do_not_remember_the_last_person(engine: AsyncEngine) -> None:
    asha, ravi = await two_people(engine)

    async def look(user: uuid.UUID) -> bool:
        async with user_scope(engine, user) as session:
            await asyncio.sleep(0)
            return (await session.scalars(select(UserRow.id))).all() == [user]

    assert all(await asyncio.gather(*(look(u) for u in [asha, ravi] * 20)))
    async with session_scope(engine) as session:
        assert await session.scalar(text("SELECT current_user = session_user"))


# ---------- the rest ----------


async def test_fifty_clicks_at_once_do_not_pass_the_limit(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    mine = bearer(make_pass(await sign_up(engine)))
    await client.get("/api/me", headers=mine)
    answers = await asyncio.gather(
        *(client.post("/api/tokens", headers=mine, json={"name": f"{n}"}) for n in range(50))
    )
    codes = [a.status_code for a in answers]
    assert (codes.count(201), codes.count(409)) == (10, 40)


async def test_the_first_visit_from_two_tabs_makes_one_user(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    auth_id = await sign_up(engine)
    mine = bearer(make_pass(auth_id))
    answers = await asyncio.gather(*(client.get("/api/me", headers=mine) for _ in range(8)))
    assert {a.status_code for a in answers} == {200}
    async with session_scope(engine) as session:
        found = await session.scalars(select(UserRow.id).where(UserRow.auth_id == auth_id))
        assert len(found.all()) == 1


async def test_deleting_the_account_deletes_everything(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    auth_id = await sign_up(engine)
    mine = bearer(make_pass(auth_id))
    key = (await client.post("/api/tokens", headers=mine, json={"name": "Claude"})).json()["token"]
    async with session_scope(engine) as session:
        await session.execute(auth_users.delete().where(auth_users.c.id == auth_id))
    assert (await client.get("/api/me", headers=bearer(key))).status_code == 401
    assert (await client.get("/api/me", headers=mine)).status_code == 401


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"budget": 0}, 422),
        ({"diet": None}, 422),
        ({"allergens": None}, 422),
        ({"allergens": ["sesame"]}, 422),
        ({"city": "Atlantis"}, 404),
        ({"lat": 18.5}, 422),
        ({"lat": 28.6, "lng": 77.2}, 422),  # Delhi, for someone in Pune.
        ({"id": str(uuid.uuid4())}, 422),
        ({"address": "   "}, 422),
        ({"address": "12 MG Road", "lat": 18.52, "lng": 73.86}, 200),
        ({"address": None, "budget": None}, 200),
        ({}, 200),
    ],
)
async def test_profile_rules(
    client: httpx.AsyncClient, engine: AsyncEngine, change: dict[str, Any], status: int
) -> None:
    mine = bearer(make_pass(await sign_up(engine)))
    assert (await client.patch("/api/me", headers=mine, json={"city": "Pune"})).status_code == 200
    assert (await client.patch("/api/me", headers=mine, json=change)).status_code == status


# ---------- nothing important changes by accident ----------


Mine = tuple[httpx.AsyncClient, dict[str, str]]


@pytest.fixture
async def asha(client: httpx.AsyncClient, engine: AsyncEngine) -> Mine:
    """Vegetarian, no peanut, lives in Hyderabad."""
    mine = bearer(make_pass(await sign_up(engine)))
    start = {"diet": "veg", "allergens": ["peanut"], "city": "Hyderabad", "address": "4 Tank Road"}
    assert (await client.patch("/api/me", headers=mine, json=start)).status_code == 200
    return client, mine


async def test_an_old_browser_tab_cannot_remove_an_allergy(asha: Mine) -> None:
    client, mine = asha
    await client.patch("/api/me", headers=mine, json={"allergens": ["soy"]})
    # The old tab knows only peanut and adds egg. Soy, added on the phone, must survive.
    me = await client.patch("/api/me", headers=mine, json={"allergens": ["peanut", "egg"]})
    assert me.json()["allergens"] == ["egg", "peanut", "soy"]
    me = await client.patch("/api/me", headers=mine, json={"allergens": []})
    assert me.json()["allergens"] == ["egg", "peanut", "soy"]


async def test_an_allergen_is_allowed_again_only_by_name(asha: Mine) -> None:
    client, mine = asha
    await client.patch("/api/me", headers=mine, json={"allergens": ["soy"]})
    yes = {"leaving": {"allergens": ["peanut"]}}
    me = await client.patch("/api/me", headers=mine, json=yes)
    assert me.json()["allergens"] == ["soy"]


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"diet": "jain"}, 200),  # Stricter needs no question.
        ({"diet": "nonveg"}, 409),
        ({"diet": "eggetarian"}, 409),
        ({"diet": "nonveg", "leaving": {"diet": "jain"}}, 409),  # Said yes to something else.
        ({"diet": "nonveg", "leaving": {"diet": "veg"}}, 200),
        ({"city": "Hyderabad"}, 200),
        ({"city": "Bengaluru"}, 409),
        ({"city": "Bengaluru", "leaving": {"city": "Pune"}}, 409),
        ({"city": "Bengaluru", "leaving": {"city": "Hyderabad"}}, 200),
        ({"allergens": ["soy"], "leaving": {"allergens": ["soy"]}}, 422),
    ],
)
async def test_giving_something_up_needs_a_clear_yes(
    asha: Mine, change: dict[str, Any], status: int
) -> None:
    client, mine = asha
    before = (await client.get("/api/me", headers=mine)).json()
    answer = await client.patch("/api/me", headers=mine, json=change)
    assert answer.status_code == status
    if status != 200:
        assert (await client.get("/api/me", headers=mine)).json() == before


async def test_a_refused_change_changes_nothing_at_all(asha: Mine) -> None:
    client, mine = asha
    both = {"allergens": ["egg"], "budget": 900, "city": "Pune"}  # The city was not agreed.
    assert (await client.patch("/api/me", headers=mine, json=both)).status_code == 409
    me = (await client.get("/api/me", headers=mine)).json()
    assert (me["allergens"], me["budget"], me["city"]) == (["peanut"], None, "Hyderabad")


async def test_every_city_keeps_its_own_address(asha: Mine) -> None:
    client, mine = asha

    async def move(old: str, new: str, **more: Any) -> dict[str, Any]:
        change = {"city": new, "leaving": {"city": old}, **more}
        answer = await client.patch("/api/me", headers=mine, json=change)
        assert answer.status_code == 200, answer.text
        me: dict[str, Any] = answer.json()
        return me

    # A Hyderabad address must never show up, or be delivered to, in Bengaluru.
    assert (await move("Hyderabad", "Bengaluru"))["address"] is None
    await move("Bengaluru", "Pune", address="7 Lake View", lat=18.52, lng=73.86)
    back = await move("Pune", "Hyderabad")
    assert back["address"] == "4 Tank Road"
    assert back["lat"] is None
    assert [p["city"] for p in back["places"]] == ["Hyderabad", "Pune"]
    assert (await move("Hyderabad", "Pune"))["lat"] == 18.52


async def test_a_location_in_another_city_gives_an_offer(asha: Mine) -> None:
    client, mine = asha
    answer = await client.patch("/api/me", headers=mine, json={"lat": 18.52, "lng": 73.86})
    assert (answer.status_code, answer.json()["nearest_city"]) == (422, "Pune")
    answer = await client.patch("/api/me", headers=mine, json={"lat": 48.85, "lng": 2.35})
    assert (answer.status_code, answer.json()["nearest_city"]) == (422, None)


async def test_the_history_shows_who_did_what(asha: Mine) -> None:
    client, mine = asha
    made = await client.post("/api/tokens", headers=mine, json={"name": "Claude"})
    key = bearer(made.json()["token"])
    for _ in range(3):
        await client.get("/api/me", headers=key)
    await client.patch("/api/me", headers=mine, json={"leaving": {"allergens": ["peanut"]}})
    seen = [
        (e["kind"], e["what"], e["by"])
        for e in (await client.get("/api/history", headers=mine)).json()
    ]
    assert seen[:3] == [
        ("allergen_allowed", "peanut", "website"),
        ("key_first_used", "Claude", "Claude"),
        ("key_made", "Claude", "website"),
    ]
    assert (await client.get("/api/history", headers=key)).status_code == 403


async def test_too_many_test_users_from_one_place(client: httpx.AsyncClient) -> None:
    body = {"diet": "keto"}  # Refused later, so this fills nothing.
    codes = [(await client.post("/api/eval/token", json=body)).status_code for _ in range(125)]
    assert codes[0] == 422
    assert codes[-1] == 429


def test_the_sign_in_secret_is_made_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TWIGGY_AUTH_SECRET", raising=False)
    env = tmp_path / ".env"
    assert not make_auth_secret(env)
    env.write_text("TWIGGY_DATABASE_URL=postgresql://x?a=b", "utf-8")
    assert make_auth_secret(env)
    first = env.read_text("utf-8")
    assert first.startswith("TWIGGY_DATABASE_URL=postgresql://x?a=b\n")
    assert len(first.split("TWIGGY_AUTH_SECRET=")[1].strip()) == 64
    assert not make_auth_secret(env)
    assert env.read_text("utf-8") == first
