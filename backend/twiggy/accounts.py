"""Who is asking, what they told us about themselves, and the AI assistants that they let in."""

import hashlib
import json
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any, Self
from urllib.parse import urlsplit

import jwt
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.auth_tables import auth_app_consents, auth_apps, auth_keys
from twiggy.dataset import Allergen
from twiggy.db import quick_look, session_scope, user_scope
from twiggy.policies import current_policies
from twiggy.safety import Diet, is_looser
from twiggy.tables import UserEventRow, UserPlaceRow, UserRow, UserTokenRow
from twiggy.understand import Words

# These three must match web/src/auth/options.ts.
WEBSITE = "twiggy-web"
BACKEND = "twiggy-backend"
ORDER_FOOD = "order_food"

KEY_START = "twg_"
# The key of a friend without an account. It opens one shared dabba and nothing else.
GUEST_START = "twf_"
# Writing "last used" on every request would be wasteful.
NOTE_USE_EVERY = timedelta(minutes=1)
# Any program may introduce itself. Whoever is never let in is forgotten after this time.
FORGET_STRANGERS_AFTER = timedelta(days=1)
REMEMBERED = 10_000


class Door(StrEnum):
    """How someone came in."""

    WEBSITE = "website"
    KEY = "key"
    # An AI app such as Claude, after the person signed in and allowed it.
    APP = "app"
    GUEST = "guest"


@dataclass(frozen=True, slots=True)
class Person:
    id: uuid.UUID
    door: Door
    # The name of the key, or where the AI app lives, for the history.
    key: str | None = None

    @property
    def name(self) -> str:
        return self.key or "website"


# ---------- profile ----------


class Place(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    city: str
    address: str | None
    lat: float | None
    lng: float | None


class Profile(BaseModel):
    """None means "not asked yet". That is different from an empty allergen list."""

    diet: Diet | None
    allergens: list[Allergen] | None
    city: str | None
    address: str | None
    lat: float | None
    lng: float | None
    budget: int | None
    places: list[Place]
    """Every city with a saved address. The one above belongs to `city`."""


Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Budget = Annotated[int, Field(gt=0, le=100_000)]


class Leaving(BaseModel):
    """What someone said yes to giving up. See `ProfileChange`."""

    model_config = ConfigDict(extra="forbid")

    allergens: set[Allergen] = set()
    diet: Diet | None = None
    city: str | None = None


class ProfileChange(BaseModel):
    """Only the fields that are sent change. A diet or allergy answer cannot be un-asked.

    Becoming safer is free: sent allergens are added. Everything that could hurt must name what
    it leaves behind: `leaving.allergens` to allow one again, `leaving.diet` for a looser diet,
    `leaving.city` to move. So a slip, a bug or an old browser tab cannot do it by accident.
    """

    model_config = ConfigDict(extra="forbid")

    diet: Diet = Diet.VEG
    allergens: set[Allergen] = set()
    city: str = ""
    address: Address | None = None
    lat: Annotated[float | None, Field(ge=-90, le=90)] = None
    lng: Annotated[float | None, Field(ge=-180, le=180)] = None
    budget: Budget | None = None
    leaving: Leaving = Leaving()

    @model_validator(mode="after")
    def check(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        if self.allergens & self.leaving.allergens:
            raise ValueError("the same allergen cannot be added and allowed again")
        return self


class NotAgreed(Exception):
    """The change gives up something that the person was not asked about."""


async def read_profile(engine: AsyncEngine, person: Person) -> Profile:
    async with user_scope(engine, person.id) as session:
        return await _profile(session, person)


async def _profile(session: AsyncSession, person: Person) -> Profile:
    row = (await session.scalars(select(UserRow).where(UserRow.id == person.id))).one()
    saved = await session.scalars(
        select(UserPlaceRow).where(UserPlaceRow.user_id == person.id).order_by(UserPlaceRow.city)
    )
    places = [Place.model_validate(p) for p in saved]
    here = next((p for p in places if p.city == row.city), None)
    return Profile.model_validate(
        {
            **{name: getattr(row, name) for name in ("diet", "allergens", "city", "budget")},
            **{name: getattr(here, name, None) for name in ("address", "lat", "lng")},
            "places": places,
        }
    )


async def change_profile(engine: AsyncEngine, person: Person, change: ProfileChange) -> Profile:
    sent = change.model_fields_set
    async with user_scope(engine, person.id) as session:
        # The lock makes two devices change the profile one after the other.
        now = (
            await session.scalars(select(UserRow).where(UserRow.id == person.id).with_for_update())
        ).one()
        events: list[tuple[str, str]] = []

        if "allergens" in sent or (now.allergens and change.leaving.allergens):
            before = {Allergen(a) for a in now.allergens or ()}
            after = (before - change.leaving.allergens) | change.allergens
            now.allergens = sorted(after)
            events += [("allergen_added", a) for a in sorted(after - before)]
            events += [("allergen_allowed", a) for a in sorted(before - after)]
        if "diet" in sent and change.diet != now.diet:
            if now.diet and is_looser(change.diet, than=Diet(now.diet)):
                _agreed(change.leaving.diet, now.diet)
            now.diet = change.diet
            events.append(("diet", change.diet))
        if "city" in sent and change.city != now.city:
            if now.city:
                _agreed(change.leaving.city, now.city)
            now.city = change.city
            events.append(("city", change.city))
        if "budget" in sent:
            now.budget = change.budget
        await session.flush()

        place = {name: getattr(change, name) for name in ("address", "lat", "lng") if name in sent}
        if place:
            if now.city is None:
                raise NotAgreed("Choose a city first.")
            await session.execute(
                postgresql.insert(UserPlaceRow)
                .values(user_id=person.id, city=now.city, **place)
                .on_conflict_do_update(index_elements=["user_id", "city"], set_=place)
            )
        await _note(session, person, events)
        return await _profile(session, person)


def _agreed(left: str | None, saved: str) -> None:
    if left != saved:
        raise NotAgreed("Your profile was changed somewhere else. Look at it again.")


# ---------- history ----------


class Event(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    at: datetime
    kind: str
    what: str
    by: str


async def _note(session: AsyncSession, person: Person, events: list[tuple[str, str]]) -> None:
    if events:
        await session.execute(
            insert(UserEventRow),
            [
                {"user_id": person.id, "kind": kind, "what": what, "by": person.name}
                for kind, what in events
            ],
        )


async def list_events(engine: AsyncEngine, person: Person, count: int) -> list[Event]:
    async with user_scope(engine, person.id) as session:
        rows = await session.scalars(
            select(UserEventRow)
            .where(UserEventRow.user_id == person.id)
            .order_by(UserEventRow.at.desc())
            .limit(count)
        )
        return [Event.model_validate(row) for row in rows]


# ---------- keys for AI assistants ----------


class TokenInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    ending: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None


class NewToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    days: Annotated[int | None, Field(gt=0, le=365)] = 90


class CreatedToken(TokenInfo):
    token: str
    """Shown once. It cannot be read again, because only a hash is stored."""


class TooManyTokens(Exception):
    pass


def _hash(token: str) -> str:
    # A key has 256 random bits, so nobody can guess it. A slow password hash is not needed.
    return hashlib.sha256(token.encode()).hexdigest()


_INFO = [getattr(UserTokenRow, name) for name in TokenInfo.model_fields]


async def add_token(
    session: AsyncSession, user_id: uuid.UUID, new: NewToken, start: str = KEY_START
) -> CreatedToken:
    token = start + secrets.token_urlsafe(32)
    row = await session.execute(
        insert(UserTokenRow)
        .values(
            user_id=user_id,
            name=new.name,
            hash=_hash(token),
            ending=token[-4:],
            expires_at=datetime.now(UTC) + timedelta(days=new.days) if new.days else None,
        )
        .returning(*_INFO)
    )
    return CreatedToken(token=token, **row.one()._asdict())


async def list_tokens(engine: AsyncEngine, person: Person) -> list[TokenInfo]:
    async with user_scope(engine, person.id) as session:
        rows = await session.execute(
            select(*_INFO)
            .where(UserTokenRow.user_id == person.id)
            .order_by(UserTokenRow.created_at.desc())
        )
        return [TokenInfo.model_validate(row) for row in rows]


async def create_token(engine: AsyncEngine, person: Person, new: NewToken) -> CreatedToken:
    async with session_scope(engine) as session:
        most = (await current_policies(session)).tokens_per_user
    async with user_scope(engine, person.id) as session:
        # Locking the user makes two clicks at the same moment count one after the other.
        await session.execute(select(UserRow.id).where(UserRow.id == person.id).with_for_update())
        count = await session.scalar(
            select(func.count(UserTokenRow.id)).where(UserTokenRow.user_id == person.id)
        )
        if (count or 0) >= most:
            raise TooManyTokens
        await _note(session, person, [("key_made", new.name)])
        return await add_token(session, person.id, new)


async def delete_token(engine: AsyncEngine, person: Person, token_id: uuid.UUID) -> bool:
    async with user_scope(engine, person.id) as session:
        gone = await session.scalar(
            delete(UserTokenRow)
            .where(UserTokenRow.id == token_id, UserTokenRow.user_id == person.id)
            .returning(UserTokenRow.name)
        )
        if gone is not None:
            await _note(session, person, [("key_removed", gone)])
        return gone is not None


# ---------- AI apps that someone let in ----------

LONGEST_NAME = 60
ON_THIS_COMPUTER = {"localhost", "127.0.0.1", "::1"}


def lives_at(client_id: str, redirect_uris: list[str]) -> str:
    """Where an app really is, such as "claude.ai".

    An app may call itself anything, also "Claude". So people see the address instead, which it
    cannot invent: the website it described itself on, or everywhere our answers are sent to.
    """
    if client_id.startswith("https://"):
        return (urlsplit(client_id).hostname or "?")[:LONGEST_NAME]
    names = {urlsplit(uri).hostname or "?" for uri in redirect_uris}
    hosts = sorted({"this computer" if name in ON_THIS_COMPUTER else name for name in names})
    first, more = hosts[:2], len(hosts) - 2
    return ", ".join(first)[:LONGEST_NAME] + (f" and {more} more" if more > 0 else "")


class ConnectedApp(BaseModel):
    id: str
    name: str
    connected_at: datetime
    last_used_at: datetime | None


async def list_apps(engine: AsyncEngine, person: Person) -> list[ConnectedApp]:
    async with user_scope(engine, person.id) as session:
        rows = (await session.execute(text("SELECT * FROM my_apps()"))).all()
    return [
        ConnectedApp(
            id=r.id,
            name=lives_at(r.client_id, r.redirect_uris),
            connected_at=r.connected_at,
            last_used_at=r.last_used_at,
        )
        for r in rows
    ]


async def remove_app(engine: AsyncEngine, person: Person, app_id: str) -> bool:
    known = next((a for a in await list_apps(engine, person) if a.id == app_id), None)
    if known is None:
        return False
    async with user_scope(engine, person.id) as session:
        gone = await session.scalar(text("SELECT remove_my_app(:app)"), {"app": app_id})
        if gone:
            await _note(session, person, [("app_removed", known.name)])
        return bool(gone)


# ---------- who is asking ----------


class NotSignedIn(Exception):
    pass


def _issuer(token: str) -> object:
    """Only to choose how to check a pass. Whoever lies here fails that check."""
    try:
        return jwt.decode(token, options={"verify_signature": False}).get("iss")
    except jwt.PyJWTError:
        return None


class DoorKeeper:
    """Turns the text after "Bearer" into a person. Every wrong text gets the same answer."""

    def __init__(self, engine: AsyncEngine, site: str) -> None:
        self._engine = engine
        self._site = site
        self._public_keys: dict[str, jwt.PyJWK] = {}
        self._looked_at = float("-inf")
        self._users: dict[str, uuid.UUID] = {}

    async def let_in(self, bearer: str, *, guests: bool = False, apps: bool = False) -> Person:
        """`guests` only where a friend without an account may go. The key was made with its first
        letters, so a guest cannot turn it into another kind. `apps` only on the MCP server: what
        Claude holds is made for that one place and opens nothing else."""
        if bearer.startswith(KEY_START):
            return await self._with_key(bearer, Door.KEY)
        if bearer.startswith(GUEST_START) and guests:
            return await self._with_key(bearer, Door.GUEST)
        if apps and _issuer(bearer) == self._site:
            return await self._with_app(bearer)
        return await self._from_website(bearer)

    async def _with_key(self, token: str, door: Door) -> Person:
        now = datetime.now(UTC)
        async with quick_look(self._engine) as look:
            row = (
                await look.execute(
                    select(
                        UserTokenRow.id,
                        UserTokenRow.user_id,
                        UserTokenRow.name,
                        UserTokenRow.last_used_at,
                    )
                    .join(UserRow, UserRow.id == UserTokenRow.user_id)
                    .where(
                        UserTokenRow.hash == _hash(token),
                        UserTokenRow.expires_at.is_(None) | (UserTokenRow.expires_at > now),
                        UserRow.delete_after.is_(None) | (UserRow.delete_after > now),
                    )
                )
            ).one_or_none()
        if row is None:
            raise NotSignedIn
        person = Person(row.user_id, door, row.name)
        if row.last_used_at is None or now - row.last_used_at > NOTE_USE_EVERY:
            await self._note_use(row.id, person, now)
        return person

    async def _note_use(self, token_id: uuid.UUID, person: Person, now: datetime) -> None:
        async with session_scope(self._engine) as session:
            first = await session.scalar(
                update(UserTokenRow)
                .where(UserTokenRow.id == token_id, UserTokenRow.last_used_at.is_(None))
                .values(last_used_at=now)
                .returning(UserTokenRow.id)
            )
            if first:
                await _note(session, person, [("key_first_used", person.name)])
            else:
                await session.execute(
                    update(UserTokenRow).where(UserTokenRow.id == token_id).values(last_used_at=now)
                )

    async def _with_app(self, token: str) -> Person:
        """An AI app shows a pass that the website signed after the person allowed it. The pass
        lives for an hour. So that "Remove" works in the same second, every call also looks if
        the person still allows this app."""
        claims = await self._read(token, issuer=self._site, audience=f"{self._site}/mcp")
        app = claims.get("azp")
        if not isinstance(app, str) or ORDER_FOOD not in str(claims.get("scope", "")).split():
            raise NotSignedIn
        async with quick_look(self._engine) as look:
            row = (
                await look.execute(
                    select(
                        auth_app_consents.c.id,
                        auth_app_consents.c.last_used_at,
                        auth_apps.c.redirect_uris,
                    )
                    .join(auth_apps, auth_apps.c.client_id == auth_app_consents.c.client_id)
                    .where(
                        auth_app_consents.c.user_id == claims["sub"],
                        auth_apps.c.client_id == app,
                        auth_apps.c.disabled.is_not(True),
                    )
                    .limit(1)
                )
            ).one_or_none()
        if row is None:
            raise NotSignedIn
        person = Person(
            await self._user_of(claims["sub"]), Door.APP, lives_at(app, row.redirect_uris)
        )
        now = datetime.now(UTC)
        if row.last_used_at is None or now - row.last_used_at > NOTE_USE_EVERY:
            await self._note_app_use(row.id, person, now)
        return person

    async def _note_app_use(self, consent: str, person: Person, now: datetime) -> None:
        table = auth_app_consents
        async with session_scope(self._engine) as session:
            first = await session.scalar(
                update(table)
                .where(table.c.id == consent, table.c.last_used_at.is_(None))
                .values(last_used_at=now)
                .returning(table.c.id)
            )
            if not first:
                await session.execute(
                    update(table).where(table.c.id == consent).values(last_used_at=now)
                )
                return
            await _note(session, person, [("app_first_used", person.name)])
            allowed = select(table.c.id).where(table.c.client_id == auth_apps.c.client_id)
            await session.execute(
                delete(auth_apps).where(
                    auth_apps.c.created_at < now - FORGET_STRANGERS_AFTER, ~allowed.exists()
                )
            )

    async def _read(self, token: str, *, issuer: str, audience: str) -> dict[str, Any]:
        try:
            key = await self._public_key(jwt.get_unverified_header(token).get("kid", ""))
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=["EdDSA"],
                audience=audience,
                issuer=issuer,
                leeway=10,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError:
            raise NotSignedIn from None
        return claims

    async def _from_website(self, token: str) -> Person:
        """The website signs a 5-minute pass for each signed-in person."""
        claims = await self._read(token, issuer=WEBSITE, audience=BACKEND)
        return Person(await self._user_of(claims["sub"]), Door.WEBSITE)

    async def _public_key(self, kid: str) -> jwt.PyJWK:
        # An unknown key id may be a new key. Look again, but not for every made-up id.
        if kid not in self._public_keys and time.monotonic() - self._looked_at > 5:
            async with session_scope(self._engine) as session:
                rows = (await session.execute(select(auth_keys.c.id, auth_keys.c.public_key))).all()
            self._public_keys = {
                r.id: jwt.PyJWK(json.loads(r.public_key), algorithm="EdDSA") for r in rows
            }
            # Without any key yet (a new database), the very first sign-in must not wait.
            self._looked_at = time.monotonic() if rows else float("-inf")
        if kid not in self._public_keys:
            raise NotSignedIn
        return self._public_keys[kid]

    async def _user_of(self, auth_id: str) -> uuid.UUID:
        """This never changes, so it is remembered. `user_scope` notices deleted accounts."""
        if auth_id not in self._users:
            if len(self._users) >= REMEMBERED:
                self._users.clear()
            self._users[auth_id] = await self._find_or_make(auth_id)
        return self._users[auth_id]

    async def _find_or_make(self, auth_id: str) -> uuid.UUID:
        find = select(UserRow.id).where(UserRow.auth_id == auth_id)
        async with quick_look(self._engine) as look:
            if found := await look.scalar(find):
                return found
        try:
            async with session_scope(self._engine) as session:
                await session.execute(
                    postgresql.insert(UserRow).values(auth_id=auth_id).on_conflict_do_nothing()
                )
                made = await session.scalar(find)
        except IntegrityError:
            raise NotSignedIn from None  # The account was deleted a moment ago.
        if made is None:
            raise NotSignedIn
        return made


# ---------- test users ----------


def _squeeze(text: object) -> str:
    return re.sub(r"[^a-z]", "", str(text).lower())


class TestProfile(BaseModel):
    """The profile sent by the contest's tests. Spelling such as "Non-Veg" is accepted, but an
    allergen we have no data about is refused: pretending to check it would be dangerous."""

    __test__ = False  # Not a test class, whatever pytest thinks of the name.

    diet: Diet
    allergens: set[Allergen] = set()
    city: str | None = None
    budget: Budget | None = None

    @classmethod
    def read(cls, body: dict[str, object], words: Words, cities: tuple[str, ...]) -> Self:
        known: dict[str, set[Allergen]] = {_squeeze(a): {a} for a in Allergen}
        for word, allergens in words.allergens.items():
            known.setdefault(_squeeze(word), set(allergens))
        known |= {f"{word}s": allergens for word, allergens in known.items()}
        diets: dict[str, Diet] = {
            **{_squeeze(d): d for d in Diet},
            **{_squeeze(w): d for w, d in words.diet_names.items()},
        }
        towns = {**{_squeeze(c): c for c in cities}, **words.city_names}

        given = body.get("allergens") or []
        listed = given if isinstance(given, list) else [given]
        unknown = [a for a in listed if _squeeze(a) not in known]
        if unknown:
            raise ValueError(
                f"Unknown allergens: {unknown}. Dishes are only labelled with: "
                + ", ".join(Allergen)
            )
        city = body.get("city")
        if city and _squeeze(city) not in towns:
            raise ValueError(f"Unknown city: {city!r}. Twiggy is in: {', '.join(cities)}")
        return cls.model_validate(
            {
                "diet": diets.get(_squeeze(body.get("diet")), body.get("diet")),
                "allergens": {a for word in listed for a in known[_squeeze(word)]},
                "city": towns[_squeeze(city)] if city else None,
                "budget": body.get("budget"),
            }
        )

    @field_validator("budget", mode="before")
    @classmethod
    def whole_rupees(cls, value: object) -> object:
        return int(value) if isinstance(value, float) and value >= 1 else value


async def create_test_user(engine: AsyncEngine, profile: TestProfile) -> str:
    async with session_scope(engine) as session:
        days = (await current_policies(session)).test_user_days
        await session.execute(delete(UserRow).where(UserRow.delete_after < func.now()))
        user_id = await session.scalar(
            insert(UserRow)
            .values(
                diet=profile.diet,
                allergens=sorted(profile.allergens),
                city=profile.city,
                budget=profile.budget,
                delete_after=datetime.now(UTC) + timedelta(days=days),
            )
            .returning(UserRow.id)
        )
        if user_id is None:
            raise RuntimeError("Postgres did not return the new user")
        return (await add_token(session, user_id, NewToken(name="Test", days=days))).token
