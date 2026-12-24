"""A person's own profile and keys."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from twiggy.accounts import (
    CreatedToken,
    Event,
    NewToken,
    NotAgreed,
    Profile,
    ProfileChange,
    TokenInfo,
    TooManyTokens,
    change_profile,
    create_token,
    delete_token,
    list_events,
    list_tokens,
    read_profile,
)
from twiggy.api.deps import Engine, OpenCounter, SomePerson, WebsitePerson, known_city, rings
from twiggy.delivery import Point

router = APIRouter(prefix="/api", tags=["me"], dependencies=[Depends(rings)])


@router.get("/me")
async def me(engine: Engine, person: SomePerson) -> Profile:
    return await read_profile(engine, person)


@router.patch("/me", response_model=Profile)
async def change_me(
    engine: Engine, counter: OpenCounter, person: WebsitePerson, change: ProfileChange
) -> Profile | JSONResponse:
    if "city" in change.model_fields_set:
        known_city(counter, change.city)
    if change.lat is not None and change.lng is not None:
        home = Point(change.lat, change.lng)
        city = change.city or (await read_profile(engine, person)).city
        if city is None:
            raise HTTPException(422, "Choose a city first.")
        if not counter.menu.is_in_reach(city, home):
            # The website can offer to move there instead of only saying no.
            return JSONResponse(
                {
                    "detail": f"You seem to be far from {city}.",
                    "nearest_city": counter.menu.nearest_city(home),
                },
                422,
            )
    try:
        return await change_profile(engine, person, change)
    except NotAgreed as problem:
        raise HTTPException(409, str(problem)) from None


@router.get("/history")
async def history(engine: Engine, person: WebsitePerson) -> list[Event]:
    """The newest changes to this account, and who made them."""
    return await list_events(engine, person, count=30)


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
