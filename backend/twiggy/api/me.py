"""A person's own profile and keys."""

import uuid

from fastapi import APIRouter, HTTPException

from twiggy.accounts import (
    CreatedToken,
    NewToken,
    Profile,
    ProfileChange,
    TokenInfo,
    TooManyTokens,
    change_profile,
    create_token,
    delete_token,
    list_tokens,
    read_profile,
)
from twiggy.api.deps import Engine, OpenCounter, SomePerson, WebsitePerson, known_city
from twiggy.delivery import Point

router = APIRouter(prefix="/api", tags=["me"])


@router.get("/me")
async def me(engine: Engine, person: SomePerson) -> Profile:
    return await read_profile(engine, person)


@router.patch("/me")
async def change_me(
    engine: Engine, counter: OpenCounter, person: WebsitePerson, change: ProfileChange
) -> Profile:
    if "city" in change.model_fields_set:
        known_city(counter, change.city)
    if change.lat is not None and change.lng is not None:
        city = change.city or (await read_profile(engine, person)).city
        if city is None:
            raise HTTPException(422, "Choose a city first.")
        if not counter.menu.is_in_reach(city, Point(change.lat, change.lng)):
            raise HTTPException(422, f"This place is too far from {city}.")
    return await change_profile(engine, person, change)


@router.get("/tokens")
async def tokens(engine: Engine, person: WebsitePerson) -> list[TokenInfo]:
    return await list_tokens(engine, person)


@router.post("/tokens", status_code=201)
async def new_token(engine: Engine, person: WebsitePerson, new: NewToken) -> CreatedToken:
    try:
        return await create_token(engine, person, new)
    except TooManyTokens:
        raise HTTPException(409, "You have too many keys. Remove one first.") from None


@router.delete("/tokens/{token_id}", status_code=204)
async def remove_token(engine: Engine, person: WebsitePerson, token_id: uuid.UUID) -> None:
    if not await delete_token(engine, person, token_id):
        # The same answer for "not yours" and "does not exist", so nobody can probe.
        raise HTTPException(404, "There is no such key.")
