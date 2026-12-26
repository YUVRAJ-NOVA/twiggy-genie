"""Ordering together. The host is signed in. A friend needs only the link and a name."""

import uuid
from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse
from limits import parse
from pydantic import BaseModel, ConfigDict, Field

from twiggy.api.cart import REFUSALS, DishId
from twiggy.api.deps import Engine, OpenCounter, SomeFriend, TheBell, WebsitePerson
from twiggy.carts import Cart, Refused
from twiggy.dataset import Allergen
from twiggy.parties import (
    CODE,
    MOST_FRIENDS,
    Closed,
    Invitation,
    Name,
    NoSeat,
    PartyView,
    choose,
    close_party,
    look_at_invitation,
    new_guest,
    open_party,
    party_news,
    read_party,
    say_done,
    take_out,
    take_seat,
)
from twiggy.safety import Diet

router = APIRouter(prefix="/api", tags=["parties"])

Code = Annotated[str, Path(pattern=CODE)]
# For one link. A party has few people, so this only stops someone who fills the database.
JOINS = parse("30/hour")
LOOKS = parse("120/minute")

NO_SEAT = {
    "own": "This is your own dabba.",
    "full": f"This dabba is full. At most {MOST_FRIENDS} friends can join.",
    "unknown": "First say what you eat.",
}


class Host(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name


class Guest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    diet: Diet
    allergens: set[Allergen]


class Key(BaseModel):
    key: str


class Amount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: Annotated[int, Field(ge=0, le=100)]


class Done(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: bool


def _closed() -> HTTPException:
    return HTTPException(410, "This link does not work any more.")


async def _not_too_often(request: Request, limit: str, code: str) -> None:
    rule = JOINS if limit == "join" else LOOKS
    if not await request.app.state.limiter.hit(rule, f"party-{limit}", code):
        raise HTTPException(429, "Too many people at the door. Try again in a while.")


# ---------- the host ----------


@router.post("/party")
async def start(engine: Engine, counter: OpenCounter, person: WebsitePerson, host: Host) -> Cart:
    try:
        return await open_party(engine, counter, person, host.name)
    except Closed:
        raise HTTPException(422, "First say what you eat.") from None


@router.delete("/party")
async def stop(engine: Engine, counter: OpenCounter, person: WebsitePerson) -> Cart:
    return await close_party(engine, counter, person)


@router.delete("/party/friends/{friend}")
async def ask_to_leave(
    engine: Engine, counter: OpenCounter, person: WebsitePerson, friend: uuid.UUID
) -> Cart:
    return await take_out(engine, counter, person, friend, None)


@router.delete("/party/friends/{friend}/dishes/{dish_id}")
async def take_off(
    engine: Engine,
    counter: OpenCounter,
    person: WebsitePerson,
    friend: uuid.UUID,
    dish_id: DishId,
) -> Cart:
    return await take_out(engine, counter, person, friend, dish_id)


# ---------- the friends ----------


@router.get("/parties/{code}/invitation")
async def invitation(
    request: Request, engine: Engine, counter: OpenCounter, code: Code
) -> Invitation:
    await _not_too_often(request, "look", code)
    try:
        return await look_at_invitation(engine, counter, code)
    except Closed:
        raise _closed() from None


@router.post("/parties/{code}/guests")
async def join_as_guest(request: Request, engine: Engine, code: Code, guest: Guest) -> Key:
    """For someone without an account."""
    await _not_too_often(request, "join", code)
    try:
        return Key(key=await new_guest(engine, code, guest.name, guest.diet, guest.allergens))
    except Closed:
        raise _closed() from None
    except NoSeat as problem:
        raise HTTPException(409, NO_SEAT[problem.why]) from None


@router.post("/parties/{code}/seat")
async def join(
    engine: Engine, counter: OpenCounter, person: SomeFriend, code: Code, me: Host
) -> PartyView:
    """For someone who is signed in. Their saved diet and allergies count."""
    try:
        await take_seat(engine, person, code, me.name)
        return await read_party(engine, counter, person, code)
    except Closed:
        raise _closed() from None
    except NoSeat as problem:
        raise HTTPException(409, NO_SEAT[problem.why]) from None


@router.get("/parties/{code}")
async def party(engine: Engine, counter: OpenCounter, person: SomeFriend, code: Code) -> PartyView:
    try:
        return await read_party(engine, counter, person, code)
    except Closed:
        raise _closed() from None


@router.put("/parties/{code}/dishes/{dish_id}", response_model=PartyView, responses=REFUSALS)
async def put(
    engine: Engine,
    counter: OpenCounter,
    person: SomeFriend,
    code: Code,
    dish_id: DishId,
    amount: Amount,
) -> PartyView | JSONResponse:
    try:
        return await choose(engine, counter, person, code, dish_id, amount.quantity)
    except Closed:
        raise _closed() from None
    except Refused as problem:
        return JSONResponse(problem.refusal.model_dump(mode="json"), 409)


@router.put("/parties/{code}/done")
async def finished(
    engine: Engine, counter: OpenCounter, person: SomeFriend, code: Code, said: Done
) -> PartyView:
    try:
        return await say_done(engine, counter, person, code, done=said.done)
    except Closed:
        raise _closed() from None


@router.get("/parties/{code}/live", response_class=EventSourceResponse)
async def live(
    engine: Engine, counter: OpenCounter, person: SomeFriend, code: Code, bell: TheBell
) -> AsyncIterable[PartyView]:
    async for view in party_news(engine, counter, person, code, bell):
        yield view
