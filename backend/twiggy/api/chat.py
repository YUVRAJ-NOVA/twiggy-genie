"""Talking to Genie. Only from the website: a key for an assistant cannot use up Genie's limits."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from limits import parse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from twiggy.api.deps import City, Engine, OpenCounter, WebsitePerson
from twiggy.carts import DISH_ID
from twiggy.chats import (
    Busy,
    Message,
    Open,
    ProfileMissing,
    Usual,
    begin,
    read_chat,
    read_rules,
)
from twiggy.errands import DIET, AccountChange, word
from twiggy.genie import Do, Genie
from twiggy.honest import without_thinking
from twiggy.kitchen import Counter
from twiggy.orders import ORDER_ID, list_orders
from twiggy.private import Read, listen
from twiggy.safety import Diet, Rules

router = APIRouter(prefix="/api", tags=["genie"])
AT_MOST = parse("40/minute")


class Said(BaseModel):
    """Exactly one thing: words, a tapped dish, or an answer to the open question."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    dish_id: Annotated[str | None, Field(pattern=DISH_ID)] = None
    answer: bool | None = None
    question: Annotated[str | None, Field(min_length=1, max_length=100)] = None
    """The id of the question or bill that has the button."""
    edited: Annotated[str | None, Field(max_length=300)] = None
    """With a yes: what the field of the form holds."""
    change: AccountChange | None = None
    again: Annotated[str | None, Field(pattern=ORDER_ID)] = None
    start_new: bool = False
    early: bool = False
    """Spoken before the last answer was on the screen, so it cannot be a yes to it."""

    @model_validator(mode="after")
    def one_thing(self) -> "Said":
        did = (self.text or None, self.dish_id, self.answer, self.change, self.again)
        if sum(x is not None for x in did) != 1:
            raise ValueError("Send words, a dish, an answer, a change or an old order")
        if (self.answer is None) != (self.question is None):
            raise ValueError("An answer belongs to a question")
        if self.edited is not None and not self.answer:
            raise ValueError("A text belongs to a yes")
        return self


class Conversation(Usual):
    messages: list[Message]


def _genie(request: Request) -> Genie:
    genie: Genie = request.app.state.genie
    return genie


@router.get("/hello")
async def hello(
    request: Request, counter: OpenCounter, city: City, diet: Diet = Diet.NONVEG
) -> Usual:
    """What Genie says to a visitor who is not signed in yet."""
    return await _genie(request).usual(counter, Rules(diet=diet, avoid=frozenset(), city=city))


@router.get("/chat")
async def conversation(
    request: Request, engine: Engine, counter: OpenCounter, person: WebsitePerson
) -> Conversation:
    try:
        rules = await read_rules(engine, person)
    except ProfileMissing:
        raise HTTPException(422, "First say what you eat.") from None
    chat, orders = await asyncio.gather(
        read_chat(engine, person), list_orders(engine, counter, person, count=3)
    )
    usual = await _genie(request).usual(counter, rules, orders)
    return Conversation(**usual.model_dump(), messages=chat.messages if chat else [])


def _in_words(counter: Counter, said: Said) -> str:
    """What the conversation shows for a tap."""
    if said.dish_id:
        item = counter.menu.by_id.get(said.dish_id)
        if item is None:
            raise HTTPException(404, "There is no such dish.")
        return str(item.dish.name)
    if said.edited is not None:
        return "Save"
    if said.answer is not None:
        return "Yes" if said.answer else "No"
    if said.change:
        return _change_in_words(said.change)
    if said.again:
        return "The same again"
    return said.text


def _change_in_words(change: AccountChange) -> str:
    diet = DIET[change.diet] if change.diet else None
    budget = f"₹{change.budget}" if change.budget else "No limit" if change.no_budget else None
    return ", ".join(
        [
            *filter(None, (change.name, change.city, diet, budget)),
            *(f"No {word(a)}" for a in change.avoid),
            *(f"Allow {word(a)}" for a in change.allow),
        ]
    )


@router.post("/chat")
async def talk(
    request: Request, engine: Engine, counter: OpenCounter, person: WebsitePerson, said: Said
) -> StreamingResponse:
    """Streams the answer in the format of the AI SDK, which the website uses."""
    genie = _genie(request)
    if not await request.app.state.limiter.hit(AT_MOST, "genie", str(person.id)):
        raise HTTPException(429, genie.lines.says["slow_down"])

    spoken = without_thinking(said.text, counter.words)

    def hear(waiting: Open | None) -> Read:
        if not said.text:
            return Read(_in_words(counter, said))
        asked = waiting is not None and waiting.kind == "address" and not waiting.passed
        reader = counter.searcher.reader
        return listen(spoken, reader, counter.words, waiting_for_address=asked)

    try:
        chat, heard = await begin(engine, person, hear, start_new=said.start_new)
    except Busy:
        raise HTTPException(409, "Genie is still answering.") from None
    except ProfileMissing:
        raise HTTPException(422, "First say what you eat.") from None
    do = Do(
        **said.model_dump(exclude={"start_new", "text", "early"}),
        text=heard.text if said.text else "",
        private=heard.kind,
        address=heard.address,
        unsure=said.early or spoken != said.text,
    )

    async def stream() -> AsyncIterator[str]:
        yield _event({"type": "start", "messageId": str(uuid.uuid4())})
        async for part in genie.answer(person, counter, chat, do):
            yield _event(part)
        yield _event({"type": "finish"})
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"x-vercel-ai-ui-message-stream": "v1", "cache-control": "no-store"},
    )


def _event(part: dict[str, Any]) -> str:
    return f"data: {json.dumps(part, ensure_ascii=False)}\n\n"
