"""A test person who talks to Genie through the same code as the website, without the browser."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

from twiggy.accounts import Door, Person, TestProfile, create_test_user
from twiggy.carts import Cart, read_cart
from twiggy.chats import Message, Open, begin, read_chat
from twiggy.genie import Do
from twiggy.kitchen import Counter
from twiggy.main import app
from twiggy.orders import Order, list_orders
from twiggy.private import Read, listen


@dataclass
class Answer:
    said: str
    message: Message
    seconds: float
    first_sign: float
    """Until something new was on the screen."""
    cost: dict[str, Any] = field(default_factory=dict)

    @property
    def calls(self) -> int:
        return int(self.cost.get("calls") or 0)

    @property
    def dollars(self) -> float:
        return float(self.cost.get("dollars") or 0)

    @property
    def steps(self) -> list[dict[str, Any]]:
        return self.message.data("steps") or []


def _hear(said: str, counter: Counter, waiting: Open | None) -> Read:
    asked = waiting is not None and waiting.kind == "address" and not waiting.passed
    return listen(said, counter.searcher.reader, counter.words, waiting_for_address=asked)


class Customer:
    def __init__(self, person: Person) -> None:
        self.person = person
        self.answers: list[Answer] = []

    @classmethod
    async def new(cls, profile: dict[str, Any]) -> "Customer":
        """The same way as `POST /api/eval/token`."""
        token = await create_test_user(app.state.engine, TestProfile.model_validate(profile))
        return cls(replace(await app.state.keeper.let_in(token), door=Door.WEBSITE))

    async def say(self, said: str) -> Answer:
        started = time.perf_counter()
        counter = await app.state.kitchen.open()
        chat, heard = await begin(
            app.state.engine,
            self.person,
            partial(_hear, said, counter),
            start_new=not self.answers,
        )
        do = Do(text=heard.text, private=heard.kind, address=heard.address)
        cost: dict[str, Any] = {}
        first_sign: float | None = None
        async for part in app.state.genie.answer(self.person, counter, chat, do):
            if first_sign is None:
                first_sign = time.perf_counter() - started
            if part["type"] == "message-metadata":
                cost = part["messageMetadata"]
        seconds = time.perf_counter() - started
        saved = await read_chat(app.state.engine, self.person)
        if saved is None or saved.messages[-1].by != "genie":
            raise RuntimeError("Genie did not answer")
        answer = Answer(said, saved.messages[-1], seconds, first_sign or seconds, cost)
        self.answers.append(answer)
        return answer

    async def _look[T](self, read: Callable[..., Awaitable[T]], **more: Any) -> T:
        counter = await app.state.kitchen.open()
        return await read(app.state.engine, counter, self.person, **more)

    async def orders(self) -> list[Order]:
        return await self._look(list_orders, count=10)

    async def cart(self) -> Cart:
        return await self._look(read_cart)
