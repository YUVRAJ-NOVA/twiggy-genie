"""Saves conversations with Genie. Like carts and orders, each belongs to one person."""

import secrets
import uuid
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from twiggy.accounts import Person
from twiggy.dataset import Allergen
from twiggy.db import user_scope
from twiggy.explore import PlateDish
from twiggy.language import Language
from twiggy.private import Read
from twiggy.safety import Diet, Rules
from twiggy.tables import ChatMessageRow, ChatRow, UserRow
from twiggy.weather import Sky, Weather

LONGEST_ANSWER = timedelta(seconds=60)
REMEMBERED = 20  # The last ten questions and answers.

Part = dict[str, Any]


class Open(BaseModel):
    """The one thing that waits for a yes. Only a yes that our code has read can finish it."""

    id: str = Field(default_factory=lambda: secrets.token_urlsafe(9))
    """A button sends it back, so that it can only answer its own question."""
    kind: str
    """order, new_cart, again, empty, start, hold, cancel, most, account, address or name"""
    passed: bool = False
    """The person has talked about something else since. A typed yes no longer means this."""
    confirmation_id: str | None = None
    total: int | None = None
    why: list[str] = []
    """What is special about the bill, such as a large amount."""
    asked_twice: bool = False
    """A large order was explained, and the next yes is the second one."""
    order_id: str | None = None
    dish: dict[str, Any] = {}
    changes: bool = False
    """The bill changes an order that was already placed."""
    value: str | None = None
    """What the field of a form holds before the person corrects it."""
    change: dict[str, Any] = {}
    before: dict[str, Any] = {}
    """What the profile said when the question was asked."""
    until: AwareDatetime | None = None


class Memory(BaseModel):
    language: Language = Language.ENGLISH
    open: Open | None = None
    avoid: list[Allergen] = []
    """Allergies mentioned in this chat, on top of the saved ones."""
    without: list[str] = []
    """What this person avoids but the menus have no label for, such as fish."""
    told: list[str] = []
    """Of what we already said that nobody can check it."""
    asked: bool = False
    """The last answer was a question, so the next one must not be."""
    carry: dict[str, int] = {}
    """Foods that were in the cart when the person moved to another city, and how many of each."""


class Message(BaseModel):
    id: uuid.UUID
    by: str
    parts: list[Part]

    @property
    def text(self) -> str:
        return " ".join(p["text"] for p in self.parts if p["type"] == "text")

    @property
    def private(self) -> bool:
        """Never shown to a model, for example a message with an address."""
        return any(p.get("private") for p in self.parts)

    def data(self, kind: str) -> Any:
        return next((p["data"] for p in self.parts if p["type"] == f"data-{kind}"), None)


class Chat(BaseModel):
    id: uuid.UUID
    memory: Memory
    messages: list[Message]
    rules: Rules
    today: int = 0
    """Answers with a model in the last 24 hours."""


class Cost(BaseModel):
    model: str | None = None
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    dollars: Decimal = Decimal(0)
    milliseconds: int = 0


class ProfileMissing(Exception):
    """Genie must know what someone cannot eat before it offers anything."""


class Busy(Exception):
    """Genie is still answering the last message."""


async def _newest(session: AsyncSession, person: Person) -> ChatRow | None:
    return await session.scalar(
        select(ChatRow)
        .where(ChatRow.user_id == person.id)
        .order_by(ChatRow.created_at.desc())
        .limit(1)
    )


async def _messages(session: AsyncSession, chat_id: uuid.UUID, count: int) -> list[Message]:
    rows = await session.scalars(
        select(ChatMessageRow)
        .where(ChatMessageRow.chat_id == chat_id)
        .order_by(ChatMessageRow.created_at.desc())
        .limit(count)
    )
    return [Message(id=r.id, by=r.by, parts=r.parts) for r in rows][::-1]


async def _rules(session: AsyncSession, person: Person) -> Rules:
    user = await session.get_one(UserRow, person.id)
    if user.diet is None or user.allergens is None or user.city is None:
        raise ProfileMissing
    avoid = frozenset(map(Allergen, user.allergens))
    return Rules(diet=Diet(user.diet), avoid=avoid, city=user.city)


async def read_rules(engine: AsyncEngine, person: Person) -> Rules:
    async with user_scope(engine, person.id) as session:
        return await _rules(session, person)


async def read_chat(engine: AsyncEngine, person: Person, count: int = 60) -> Chat | None:
    async with user_scope(engine, person.id) as session:
        rules = await _rules(session, person)
        chat = await _newest(session, person)
        if chat is None:
            return None
        messages = await _messages(session, chat.id, count)
        memory = Memory.model_validate(chat.memory)
        return Chat(id=chat.id, memory=memory, messages=messages, rules=rules)


async def begin(
    engine: AsyncEngine, person: Person, listen: Callable[[Open | None], Read], *, start_new: bool
) -> tuple[Chat, Read]:
    """Saves what the person said, and makes sure that only one answer is written at a time.

    `listen` gets the open question and gives back the message without its secrets.
    """
    async with user_scope(engine, person.id) as session:
        rules = await _rules(session, person)
        row = None if start_new else await _newest(session, person)
        if row is None:
            await session.execute(insert(ChatRow).values(user_id=person.id))
            row = await _newest(session, person)
            if row is None:
                raise RuntimeError("The new chat is not visible to its own person")
        free = await session.scalar(
            update(ChatRow)
            .where(ChatRow.id == row.id)
            .where(or_(ChatRow.busy_until.is_(None), ChatRow.busy_until < func.now()))
            .values(busy_until=func.now() + LONGEST_ANSWER)
            .returning(ChatRow.id)
            .execution_options(synchronize_session=False)
        )
        if free is None:
            raise Busy
        messages = await _messages(session, row.id, REMEMBERED)
        memory = Memory.model_validate(row.memory)
        said = listen(memory.open)
        part = {"type": "text", "text": said.text} | ({"private": True} if said.kind else {})
        today = await session.scalar(
            select(func.count())
            .select_from(ChatMessageRow)
            .where(ChatMessageRow.user_id == person.id)
            .where(ChatMessageRow.calls > 0)
            .where(ChatMessageRow.created_at > func.now() - timedelta(days=1))
        )
        await session.execute(
            insert(ChatMessageRow).values(
                chat_id=row.id,
                user_id=person.id,
                by="person",
                parts=[part],
            )
        )
        chat = Chat(id=row.id, memory=memory, messages=messages, rules=rules, today=today or 0)
        return chat, said


async def finish(
    engine: AsyncEngine, person: Person, chat: Chat, parts: list[Part], cost: Cost
) -> None:
    async with user_scope(engine, person.id) as session:
        if parts:
            await session.execute(
                insert(ChatMessageRow).values(
                    chat_id=chat.id,
                    user_id=person.id,
                    by="genie",
                    parts=parts,
                    **cost.model_dump(),
                )
            )
        await session.execute(
            update(ChatRow)
            .where(ChatRow.id == chat.id)
            .values(memory=chat.memory.model_dump(mode="json"), busy_until=None)
        )


class Idea(BaseModel):
    text: str
    food: str | None
    """For the picture."""


class RightNow(BaseModel):
    """One dish that fits this hour or this weather, with the reason."""

    why: str
    sky: Sky | None
    """Empty: the clock is the reason, not the weather."""
    dish: PlateDish


class Usual(BaseModel):
    """What the page shows before the first message."""

    hello: str
    weather: Weather | None = None
    """Empty: nobody could tell. Then only the clock counts."""
    now: RightNow | None = None
    starters: list[Idea]
