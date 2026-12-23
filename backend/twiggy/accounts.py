"""Who is asking, what they told us about themselves, and the keys of their AI assistants."""

import hashlib
import json
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Self

import jwt
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.auth_tables import auth_keys
from twiggy.dataset import Allergen
from twiggy.db import session_scope, user_scope
from twiggy.policies import current_policies
from twiggy.safety import Diet
from twiggy.tables import UserRow, UserTokenRow
from twiggy.understand import Words

# These two must match web/src/auth/options.ts.
WEBSITE = "twiggy-web"
BACKEND = "twiggy-backend"

KEY_START = "twg_"
# Writing "last used" on every request would be wasteful.
NOTE_USE_EVERY = timedelta(minutes=1)


class Door(StrEnum):
    """How someone came in."""

    WEBSITE = "website"
    KEY = "key"


@dataclass(frozen=True, slots=True)
class Person:
    id: uuid.UUID
    door: Door


# ---------- profile ----------


class Profile(BaseModel):
    """None means "not asked yet". That is different from an empty allergen list."""

    model_config = ConfigDict(from_attributes=True)

    diet: Diet | None
    allergens: list[Allergen] | None
    city: str | None
    address: str | None
    lat: float | None
    lng: float | None
    budget: int | None


Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Budget = Annotated[int, Field(gt=0, le=100_000)]


class ProfileChange(BaseModel):
    """Only the fields that are sent change. A diet or allergy answer cannot be un-asked."""

    model_config = ConfigDict(extra="forbid")

    diet: Diet = Diet.VEG
    allergens: set[Allergen] = set()
    city: str = ""
    address: Address | None = None
    lat: Annotated[float | None, Field(ge=-90, le=90)] = None
    lng: Annotated[float | None, Field(ge=-180, le=180)] = None
    budget: Budget | None = None

    @model_validator(mode="after")
    def check_position(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        return self


async def read_profile(engine: AsyncEngine, person: Person) -> Profile:
    async with user_scope(engine, person.id) as session:
        row = (await session.scalars(select(UserRow).where(UserRow.id == person.id))).one()
        return Profile.model_validate(row)


async def change_profile(engine: AsyncEngine, person: Person, change: ProfileChange) -> Profile:
    values = change.model_dump(exclude_unset=True)
    if "allergens" in values:
        values["allergens"] = sorted(values["allergens"])
    if "city" in values and "lat" not in values:
        # The old map position is in the old city.
        values |= {"lat": None, "lng": None}
    if values:
        async with user_scope(engine, person.id) as session:
            await session.execute(update(UserRow).where(UserRow.id == person.id).values(values))
    return await read_profile(engine, person)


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


async def _add_token(session: AsyncSession, user_id: uuid.UUID, new: NewToken) -> CreatedToken:
    token = KEY_START + secrets.token_urlsafe(32)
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
        return await _add_token(session, person.id, new)


async def delete_token(engine: AsyncEngine, person: Person, token_id: uuid.UUID) -> bool:
    async with user_scope(engine, person.id) as session:
        gone = await session.scalar(
            delete(UserTokenRow)
            .where(UserTokenRow.id == token_id, UserTokenRow.user_id == person.id)
            .returning(UserTokenRow.id)
        )
        return gone is not None


# ---------- who is asking ----------


class NotSignedIn(Exception):
    pass


class DoorKeeper:
    """Turns the text after "Bearer" into a person. Every wrong text gets the same answer."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._public_keys: dict[str, jwt.PyJWK] = {}
        self._looked_at = float("-inf")

    async def let_in(self, bearer: str) -> Person:
        if bearer.startswith(KEY_START):
            return await self._with_key(bearer)
        return await self._from_website(bearer)

    async def _with_key(self, token: str) -> Person:
        now = datetime.now(UTC)
        async with session_scope(self._engine) as session:
            row = (
                await session.execute(
                    select(UserTokenRow.id, UserTokenRow.user_id, UserTokenRow.last_used_at)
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
            if row.last_used_at is None or now - row.last_used_at > NOTE_USE_EVERY:
                await session.execute(
                    update(UserTokenRow).where(UserTokenRow.id == row.id).values(last_used_at=now)
                )
        return Person(row.user_id, Door.KEY)

    async def _from_website(self, token: str) -> Person:
        """The website signs a 5-minute pass for each signed-in person."""
        try:
            key = await self._public_key(jwt.get_unverified_header(token).get("kid", ""))
            claims = jwt.decode(
                token,
                key,
                algorithms=["EdDSA"],
                audience=BACKEND,
                issuer=WEBSITE,
                leeway=10,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError:
            raise NotSignedIn from None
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
        find = select(UserRow.id).where(UserRow.auth_id == auth_id)
        async with session_scope(self._engine) as session:
            if found := await session.scalar(find):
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
        return (await _add_token(session, user_id, NewToken(name="Test", days=days))).token
