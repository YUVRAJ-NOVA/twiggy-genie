"""Genie, Twiggy's own agent. It uses the same MCP tools as every other assistant.

What one message goes through:

1. A yes or no to an open question is read and carried out by code, without a model. So a model can
   never order, spend more, or cancel. It does not even get the place_order tool.
2. For anything else, the cart, the newest order and a first search are fetched before the model
   starts, so it can mostly answer in one or two calls.
3. The model picks dishes and words. Its tool calls get the allergies and limits that our own reader
   found in the message, even if the model forgot them. Its sentences pass the honesty check.
4. If something is in the cart now, code asks for the bill and shows it.

Without a model (no key, limits used up, an outage) steps 1 and 4 work as always, and step 3 becomes
a plain search.
"""

import asyncio
import json
import logging
import random
import time
import tomllib
from collections.abc import AsyncIterator, Awaitable, Collection, Coroutine, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from mcp import Client
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from pydantic import BaseModel, Field, StringConstraints
from pydantic_ai import (
    Agent,
    ModelSettings,
    RunContext,
    Tool,
    ToolOutput,
    UsageLimits,
    capture_run_messages,
)
from pydantic_ai.exceptions import AgentRunError, ModelHTTPError
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResultEvent
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Person
from twiggy.assistant_views import DishView, dish_view
from twiggy.brains import Brains, google_brains, needs_care
from twiggy.chats import Chat, Cost, Idea, Open, Part, RightNow, Usual, finish
from twiggy.errands import AccountChange, Errands, ForTheOrder, Page
from twiggy.honest import (
    Checker,
    amounts,
    only_polite,
    read_answer,
    read_command,
    read_quantity,
    read_size,
    says_no,
    sentences,
)
from twiggy.kitchen import Counter
from twiggy.language import NAME, Language, language_of
from twiggy.menu import Item
from twiggy.offers import Offers
from twiggy.orders import Order
from twiggy.private import Private
from twiggy.safety import Rules, is_safe
from twiggy.search import Search
from twiggy.settings import Settings
from twiggy.understand import LONGEST_TEXT, Meaning
from twiggy.weather import Sky, Weather, WeatherWatch

log = logging.getLogger(__name__)

INDIA = ZoneInfo("Asia/Kolkata")
# The bill is made by code, and place_order needs a yes that code has read. Neither is offered.
FOR_THE_MODEL = ("search_restaurants", "get_menu", "add_to_cart", "track_order", "cancel_order")
# The model never needs these, and an address must not go to another company.
PRIVATE = (
    *("deliver_to", "checked_for", "next_step", "confirmation_id"),
    # These would tell which allergies are saved.
    *("hidden_for_safety", "why", "only_this_order"),
)
# Code tells how these ended, so the model is not asked for another sentence.
CODE_TELLS = (
    *("track_order", "cancel_order", "change_order", "repeat_order", "empty_cart"),
    *("change_account", "show_bill", "show"),
)
SAID = "The app has already answered this on the screen. Add nothing about it."
SHOWN = 3
SHOWN_BEFORE = 8
REPEATS = 4
ATTEMPTS = 2
# Long enough to read the bill again and to slide.
STILL_GOOD = timedelta(seconds=30)
IDEAS = 3
# The weather is a better reason for a dish than the hour.
SKY_COUNTS, HOUR_COUNTS = 2, 1
WORKING = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY")


class Meal(BaseModel):
    until: int
    hello: str
    why: str
    foods: list[str]
    starters: list[str]


class UnderThisSky(BaseModel):
    why: str
    foods: list[str]
    starters: list[str]


class Sayings(BaseModel):
    """What Genie says by itself, in one language."""

    says: dict[str, str]
    says_in_turns: dict[str, list[str]] = {}
    """Sentences that come up often, so that Genie does not sound like a machine."""
    chips: dict[str, str] = {}
    """Suggestions to tap. Each is a command that code understands as well."""


class Lines(Sayings):
    """genie.toml. The other languages have files of their own."""

    instructions: str
    did: dict[str, str]
    meals: list[Meal]
    skies: dict[Sky, UnderThisSky]

    def meal(self, now: datetime) -> Meal:
        hour = now.astimezone(INDIA).hour
        return next(m for m in self.meals if hour < m.until)


def _toml(name: str) -> dict[str, Any]:
    return tomllib.loads(Path(__file__).with_name(name).read_text("utf-8"))


def load_lines() -> Lines:
    return Lines.model_validate(_toml("genie.toml"))


def load_sayings(lines: Lines) -> dict[Language, Sayings]:
    return {
        Language.ENGLISH: lines,
        Language.HINGLISH: Sayings.model_validate(_toml("genie.hinglish.toml")),
        Language.HINDI: Sayings.model_validate(_toml("genie.hindi.toml")),
    }


Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Question(BaseModel):
    """Ask the person one short question, with answers to tap. Ends your turn."""

    question: str = Field(max_length=160, description="In the language of the person")
    options: list[Short] = Field(
        min_length=2,
        max_length=4,
        description="Real choices of food that search_restaurants can find, such as "
        '"Paneer biryani" or "Something sweet"',
    )


class Do(BaseModel):
    """What the person did: typed something, tapped a dish, or answered with a button."""

    text: str = ""
    dish_id: str | None = None
    answer: bool | None = None
    question: str | None = None
    """The id of the question or bill that has the button."""
    edited: str | None = None
    """What the field of the form held when it was saved."""
    change: AccountChange | None = None
    again: str | None = None
    """The id of an old order."""
    private: Private | None = None
    address: str | None = None
    unsure: bool = False
    """Said with an "umm", or before the question was on the screen. Such a yes is asked again."""


class ToolFailed(Exception):
    """One of our own tools broke. The person hears an honest sentence."""


@dataclass
class Turn:
    """Answers one message."""

    genie: "Genie"
    person: Person
    counter: Counter
    chat: Chat
    do: Do
    tools: Client
    out: asyncio.Queue[Part | None]
    parts: dict[str, Part] = field(default_factory=dict)
    steps: list[dict[str, Any]] = field(default_factory=list)
    seen: dict[str, DishView] = field(default_factory=dict)
    found: list[str] = field(default_factory=list)
    near: bool = False
    really_there: bool = False
    not_there: bool = False
    hidden: list[str] = field(default_factory=list)
    """Why the dishes that were asked for are not safe, such as "contains egg"."""
    """No open kitchen has what this message names."""
    numbers: set[int] = field(default_factory=set)
    has_cart: bool = False
    cart_changed: bool = False
    meaning: Meaning = field(default_factory=Meaning)
    cost: Cost = field(default_factory=Cost)
    in_cart: list[str] = field(default_factory=list)
    checker: Checker | None = None
    explained: bool = False
    """The person knows why this dish is in the cart."""
    looked: bool = False
    """The model searched, so it has something to say about food."""
    code_told: bool = False
    """An answer to an errand is on the page, so the model has nothing to add."""
    if_nothing_else: str = ""
    """A line that only matters if the message was about nothing more."""

    def __post_init__(self) -> None:
        self.errands = Errands(self)
        self.offers = Offers(self)

    # ---------- what the page shows ----------

    def show(self, kind: str, data: Any) -> None:
        """The same kind again replaces the old one."""
        part = {"type": f"data-{kind}", "id": kind, "data": data}
        self.parts[kind] = part
        self.out.put_nowait(part)

    def say(self, sentence: str) -> None:
        part = self.parts.get("text")
        if part is None:
            part = self.parts["text"] = {"type": "text", "text": ""}
            self.out.put_nowait({"type": "text-start", "id": "text"})
        elif part["text"]:
            sentence = f" {sentence}"  # Each sentence arrives without the space around it.
        part["text"] += sentence
        self.out.put_nowait({"type": "text-delta", "id": "text", "delta": sentence})

    @property
    def sayings(self) -> Sayings:
        return self.genie.sayings[self.chat.memory.language]

    @property
    def says(self) -> dict[str, str]:
        return self.sayings.says

    def say_line(self, line: str, **values: Any) -> None:
        ways = self.sayings.says_in_turns.get(line) or [self.says[line]]
        self.say(ways[len(self.chat.messages) // 2 % len(ways)].format(**values))

    def suggest(self, *ideas: str) -> None:
        """What is likely to come next, one tap away."""
        self.show("next", [self.sayings.chips.get(i, i) for i in ideas])

    def card(self, dish_id: str) -> DishView:
        """A dish as the person sees it, also if no tool returned it in this turn."""
        if dish_id not in self.seen:
            self.seen[dish_id] = _card(self.counter, dish_id)
        return self.seen[dish_id]

    # ---------- the tools ----------

    async def use(
        self, tool: str, arguments: dict[str, Any] | None = None, *, quiet: bool = False
    ) -> tuple[dict[str, Any], bool]:
        """Calls one of our MCP tools. Returns its answer, and if it agreed."""
        arguments = arguments or {}
        step = {"tool": tool, "input": arguments, "state": "running", "label": "", "ms": 0}
        started = time.perf_counter()
        if not quiet:
            self.steps.append(step)
            self.show("steps", self.steps)
        result = await self.tools.call_tool(tool, arguments)
        text = getattr(result.content[0], "text", "{}") if result.content else "{}"
        answer = json.loads(text) if result.is_error else result.structured_content
        good = not result.is_error
        if not isinstance(answer, dict) or answer.get("error") == "TWIGGY_FAILED":
            raise ToolFailed(tool)
        self._look(answer)
        if not quiet:
            step |= {
                "state": "done" if good else "refused",
                "label": _label(tool, answer, arguments),
                "ms": round((time.perf_counter() - started) * 1000),
            }
            self.show("steps", self.steps)
        return answer, good

    def _look(self, answer: Any, restaurant: str | None = None) -> None:
        """Remembers every dish and amount, so Genie can only talk about what is really there."""
        if isinstance(answer, list):
            for item in answer:
                self._look(item, restaurant)
        elif isinstance(answer, dict):
            restaurant = answer.get("restaurant") or restaurant
            if "restaurant_id" in answer and "name" in answer:
                restaurant = answer["name"]
            if "dish_id" in answer and "spice" in answer:
                dish = DishView.model_validate({**answer, "restaurant": restaurant})
                self.seen[dish.dish_id] = dish
            for key, value in answer.items():
                if isinstance(value, int) and not isinstance(value, bool):
                    self.numbers.add(abs(value))
                elif isinstance(value, str):
                    self.numbers |= amounts(value)
                else:
                    self._look(value, None if key == "similar" else restaurant)

    async def for_the_model(self, tool: str, arguments: dict[str, Any]) -> str:
        """A tool call of the model, made as strict as what the person really wrote."""
        memory = self.chat.memory
        if tool in ("search_restaurants", "add_to_cart") and memory.avoid:
            also = {*(arguments.get("also_avoid") or []), *memory.avoid}
            arguments["also_avoid"] = sorted(also)
        if tool == "search_restaurants":
            arguments["query"] = self.without(str(arguments.get("query") or ""))
            arguments.setdefault("limit", 4)
            for name in ("max_price", "max_minutes"):
                stated = getattr(self.meaning, name)
                if stated is not None:
                    arguments[name] = min(arguments.get(name) or stated, stated)
        if tool == "cancel_order":
            return await _told(self, self.errands.ask_to_cancel(arguments.get("order_id")))
        if tool == "track_order":
            return await _told(self, self.errands.track(arguments.get("order_id")))
        if tool == "add_to_cart":
            # Dropping what is in the cart needs a yes, which only code may read.
            arguments.pop("start_new_cart", None)
            why = str(arguments.pop("why", ""))
            if no := self._not_what_was_asked(arguments):
                return no
            arguments["dish_id"] = str(arguments["dish_id"]).strip().upper()
            amount = arguments.get("quantity", 1)
            if isinstance(amount, int) and amount > self.counter.policies.most_of_one_dish:
                self.offers.ask_for_the_most(arguments, amount)
                self.code_told = True
                return SAID
            self._swap_the_same_food(arguments)
        answer, good = await self.use(tool, arguments)
        if tool == "add_to_cart":
            if good:
                self.cart_changed = True
                memory.open = None
                self._explain(why)
            elif answer["error"] == "OTHER_RESTAURANT":
                await self.ask_for_new_cart(Open(kind="new_cart", dish=arguments))
                return "The app now asks the person if the old cart may go. Stop here."
        self.looked = self.looked or tool in ("search_restaurants", "get_menu")
        if tool == "search_restaurants":
            self._remember_found(answer)
        return _short(_without_what_code_tells(answer))

    def without(self, query: str) -> str:
        """The search, without what this person avoids and no menu has a label for."""
        return " ".join([query, *(f"no {w}" for w in self.chat.memory.without)]).strip()

    def _tell_what_nobody_can_check(self) -> None:
        """An allergy to fish must not end in silence. Code says it, once in a chat."""
        memory = self.chat.memory
        new = [w for w in self.meaning.cannot_check if w not in memory.told]
        memory.told += new
        if serious := [w for w in new if w in self.counter.words.no_label]:
            self.say_line("no_label", what=" / ".join(serious))
        elif new:
            self.say_line("cannot_check", what=" / ".join(new))

    def _explain(self, why: str) -> None:
        """The reason came together with the dish, so the model is not asked a second time."""
        if self.checker is None:
            return
        self.checker.cart_changed = self.checker.no_questions = True
        for sentence in [*self.checker.add(why), *self.checker.rest()]:
            self.say(sentence)
            self.explained = True

    def _swap_the_same_food(self, arguments: dict[str, Any]) -> None:
        """A regular pav bhaji instead of the combo, not on top of it, unless both were wanted."""
        by_id, new = self.counter.menu.by_id, arguments["dish_id"]
        words = set(self.do.text.casefold().replace(",", " ").split())
        if arguments.get("replace_dish_id") or new in self.in_cart or new not in by_id:
            return
        if words & self.counter.words.as_well:
            return
        old = next((i for i in self.in_cart if by_id[i].food == by_id[new].food), None)
        if old:
            arguments["replace_dish_id"] = old

    def _not_what_was_asked(self, arguments: dict[str, Any]) -> str | None:
        """A dish must come from a result, and keep to the limits in this very message."""
        dish = self.seen.get(str(arguments.get("dish_id", "")).strip().upper())
        if dish is None:
            return "Refused: this id is in no result. Use only ids that a tool returned."
        item = self.counter.menu.by_id[dish.dish_id]
        reader = self.counter.searcher.reader
        if hit := [w for w in self.chat.memory.without if item.food in reader.foods_with_word(w)]:
            return f"Refused: this person avoids {hit[0]}. Offer another dish."
        named = self.meaning.foods or self.meaning.cuisines
        is_it = item.food in self.meaning.foods or item.restaurant.cuisine in self.meaning.cuisines
        if self.not_there and named and not is_it and not arguments.get("replace_dish_id"):
            # Paneer biryani was asked for, and nobody makes it now. Kadai paneer needs a yes first.
            return (
                "Refused: this is not what was asked for, and that is not available now. Say so in "
                "words, name this dish by its id as the nearest one, and wait for their answer."
            )
        amount = arguments.get("quantity", 1)
        if not isinstance(amount, int) or amount < 1:
            return None
        price, minutes = self.meaning.max_price, self.meaning.max_minutes
        if price is not None and dish.price * amount > price:
            return f"Refused: {amount} of these cost more than the ₹{price} in the message."
        if minutes is not None and dish.minutes > minutes:
            return f"Refused: it needs longer than the {minutes} minutes in the message."
        return None

    def _known(self, said: str) -> str:
        """The message without the words that our reader does not know, such as "swap"."""
        if self.meaning.similar_restaurants:
            return said
        words = [w for w in said.split() if w.strip(".,!?").casefold() not in self.meaning.unknown]
        return " ".join(words)

    def _remember_found(self, answer: dict[str, Any]) -> None:
        where = answer["restaurants"] or answer["near_matches"]
        self.near = not answer["restaurants"]
        # The best dish of each restaurant first, then the second ones.
        columns = [[d["dish_id"] for d in r["dishes"]] for r in where]
        deep = max(map(len, columns), default=0)
        found = [c[n] for n in range(deep) for c in columns if n < len(c)]
        # Three different foods are a choice, three sizes of one are not.
        foods = {i: self.counter.menu.by_id[i].food for i in found}
        first = list({foods[i]: i for i in reversed(found)}.values())
        self.found = sorted(found, key=lambda i: (i not in first, found.index(i)))

    # ---------- questions that need a yes ----------

    async def ask_for_new_cart(self, waiting: Open) -> None:
        cart, _ = await self.use("view_cart", quiet=True)
        text = self.says["ask_new_cart"].format(old=cart["restaurant"] or "")
        self.ask_yes_or_no(text, waiting)

    def ask_yes_or_no(self, question: str, waiting: Open) -> None:
        self.chat.memory.open = waiting
        self.show("ask", {"question": question, "yes": waiting.id, "options": []})

    async def bill(self, line: str | None = None) -> bool:
        """Shows the bill for the cart. From now on a yes means exactly this bill."""
        bill, good = await self.use("preview_order")
        if not good:
            self.chat.memory.open = None
            self.say(bill["message"])
            return False
        until = datetime.now(UTC) + timedelta(seconds=bill["valid_for_seconds"])
        self.chat.memory.open = Open(
            id=bill["confirmation_id"],
            kind="order",
            confirmation_id=bill["confirmation_id"],
            total=bill["total"],
            why=bill["warnings"],
            changes=bill["changes_order"] is not None,
            until=until,
        )
        self._show_bill(bill, until)
        if line:
            self.say_line(line)
        return True

    def _show_bill(self, bill: dict[str, Any], until: datetime) -> None:
        foods = self.counter.menu.by_id
        lines = [
            {
                "dish_id": x["dish_id"],
                "food": foods[x["dish_id"]].food,
                "name": x["name"],
                "quantity": x["quantity"],
                "line_total": x["line_total"],
            }
            for x in bill["lines"]
        ]
        change = bill["changes_order"]
        shown = {
            "confirmation_id": bill["confirmation_id"],
            "until": until.isoformat(),
            "restaurant": bill["restaurant"],
            "lines": lines,
            "total": bill["total"],
            "minutes": bill["minutes"],
            "difference": change["difference"] if change else None,
            "warnings": bill["warnings"],
            "again": None,
        }
        self.show("bill", shown)

    async def answered(self, yes: bool, waiting: Open) -> None:
        memory, errands = self.chat.memory, self.errands
        memory.asked = False
        if waiting.kind == "order" and yes:
            await self._place(waiting)
            return
        memory.open = None
        if not yes:
            changed = waiting.kind == "order" and waiting.changes
            self.say_line("no_change" if changed else f"no_{waiting.kind}")
            return
        match waiting.kind:
            case "cancel":
                order, good = await self.use("cancel_order", {"order_id": waiting.order_id})
                self.show("order", {"order_id": waiting.order_id})
                if good:
                    self.say_line("cancelled")
                else:
                    self.say(order["message"])
            case "new_cart":
                await self.put(**waiting.dish, start_new_cart=True)
            case "most":
                await self.put(**waiting.dish)
            case "again":
                await errands.again(waiting.order_id, new_cart=True)
            case "empty":
                await errands.empty(sure=True)
            case "start" if waiting.order_id:
                await errands.go_on(waiting.order_id, start=True)
            case "hold" if waiting.order_id:
                await errands.hold(waiting.order_id, replace_cart=True)
            case "account":
                await errands.agreed(waiting)
            case "address":
                await errands.save_address(waiting, self.do.edited)
            case "name":
                errands.form("name", value=waiting.value)

    async def _place(self, waiting: Open) -> None:
        memory = self.chat.memory
        given: dict[str, Any] = {"confirmation_id": waiting.confirmation_id}
        if waiting.asked_twice:
            given["approved_total"] = waiting.total
        order, good = await self.use("place_order", given)
        if good:
            memory.open = None
            self.show("order", {"order_id": order["order_id"]})
            self.say_line("changed" if waiting.changes else "placed")
            self.suggest("Start cooking now", "Change my order", "Cancel my order")
        elif waiting.total and order["error"].endswith("_CONFIRMATION_REQUIRED"):
            why = " ".join(waiting.why) or order["message"]
            # A new id: the button of the bill can not answer this second question.
            second = Open(**waiting.model_dump(exclude={"id", "passed"}) | {"asked_twice": True})
            self.ask_yes_or_no(f"{why} Shall I order for ₹{waiting.total}?", second)
        elif order.get("order"):
            memory.open = None
            self.show("order", {"order_id": order["order"]["order_id"]})
            self.say(order["message"])
        else:
            await self.bill("bill_again")

    async def put(self, line: str | None = "bill", **dish: Any) -> None:
        cart, good = await self.use("add_to_cart", dish)
        if good:
            await self.bill(line)
        elif cart["error"] == "OTHER_RESTAURANT":
            await self.ask_for_new_cart(Open(kind="new_cart", dish=dish))
        else:
            self.say(cart["message"])
            self.offer(cart.get("safe_instead", []))

    async def tapped(self, dish_id: str) -> None:
        dish: dict[str, Any] = {"dish_id": dish_id}
        if self.chat.memory.avoid:
            dish["also_avoid"] = self.chat.memory.avoid
        await self.put(**dish)

    def offer(self, dishes: Sequence[dict[str, Any] | DishView]) -> None:
        foods = self.counter.menu.by_id
        cards = []
        for d in dishes:
            dish = d if isinstance(d, DishView) else DishView.model_validate(d)
            cards.append(dish.model_dump(mode="json") | {"food": foods[dish.dish_id].food})
        if cards:
            self.show("dishes", cards)

    # ---------- everything else ----------

    async def _prepare(self, said: str) -> dict[str, Any]:
        """All that the model would ask for anyway, fetched at the same time."""
        memory = self.chat.memory
        reader = self.counter.searcher.reader
        self.meaning = reader.read(said[:LONGEST_TEXT], self.chat.rules.city)
        memory.avoid = sorted({*memory.avoid, *self.meaning.avoid})
        m = self.meaning
        no_label = self.counter.words.no_label.intersection(m.cannot_check)
        memory.without = sorted({*memory.without, *no_label})
        what = (m.foods, m.cuisines, m.restaurants, m.similar_restaurants)
        limits = (m.max_price, m.max_minutes, m.diet, m.sort, m.avoid)
        says_something = any(what) or any(limits) or m.spicy is not None
        jobs: list[Coroutine[Any, Any, tuple[dict[str, Any], bool]]] = [
            self.use("view_cart", quiet=True),
            self.use("track_order", quiet=True),
        ]
        if says_something and len(said) <= LONGEST_TEXT:
            avoid = {"also_avoid": memory.avoid} if memory.avoid else {}
            jobs.append(
                self.use(
                    "search_restaurants",
                    {"query": self.without(self._known(said)), "limit": 4, **avoid},
                )
            )
        weather, ((cart, _), (order, has_order), *first) = await asyncio.gather(
            self.genie.weather(self.counter, self.chat.rules.city), asyncio.gather(*jobs)
        )
        self.has_cart = bool(cart["lines"])
        self.in_cart = [x["dish_id"] for x in cart["lines"]]
        situation: dict[str, Any] = {
            "time": datetime.now(INDIA).strftime("%A %H:%M"),
            **({"weather": f"{weather.sky}, feels like {weather.feels_like}°"} if weather else {}),
            "answer_in": NAME[memory.language],
            "city": self.chat.rules.city,
            "budget": cart["budget"],
            "cart": {
                "restaurant": cart["restaurant"],
                "dishes": [
                    {k: x[k] for k in ("dish_id", "name", "quantity", "price")}
                    for x in cart["lines"]
                ],
                "total": cart["total"],
            }
            if cart["lines"]
            else "empty",
            "on_screen": self._on_screen(),
            "what_happened_before": self._before(),
            "here": self._here(),
        }
        waiting = memory.open
        if waiting and waiting.kind == "order" and cart["lines"]:
            situation["cart"]["waits_for"] = "a yes from the person to order exactly this"
        for x in cart["lines"]:
            if x["dish_id"] in self.counter.menu.by_id:
                self.card(x["dish_id"])
        for x in order["lines"] if has_order else []:
            if x["dish_id"] in self.counter.menu.by_id:
                self.card(x["dish_id"])
        if has_order and order["status"] in WORKING:
            situation["newest_order"] = _clean(order) | {"now": _now(order)}
        elif has_order:
            dishes = ", ".join(f"{x['quantity']} x {x['name']}" for x in order["lines"])
            situation["last_order"] = f"{dishes}: {order['status'].lower()}, nothing left to do"
        if cart["changes_order"]:
            situation["this_cart_changes_order"] = cart["changes_order"]["order_id"]
        if memory.avoid:
            situation["also_avoided_in_this_chat"] = memory.avoid
        if memory.without:
            situation["also_avoided_but_no_menu_has_a_label"] = memory.without
        if first:
            answer, _ = first[0]
            self._remember_found(answer)
            self.not_there = self.near
            self.hidden = sorted(answer["hidden_for_safety"])
            self.really_there = not self.near and bool(self.found)
            situation["first_look"] = _clean(_without_what_code_tells(answer))
        self._say_how_it_is_made(situation)
        return situation

    def _say_how_it_is_made(self, part: Any) -> None:
        """A fact for "is it healthy?", next to every dish that the model sees."""
        if isinstance(part, list):
            for x in part:
                self._say_how_it_is_made(x)
        elif isinstance(part, dict):
            item = self.counter.menu.by_id.get(str(part.get("dish_id")))
            if item:
                part["made"] = self.counter.words.made.get(item.food, "")
            for x in list(part.values()):
                self._say_how_it_is_made(x)

    def _here(self) -> dict[str, Any]:
        """What someone behind the counter simply knows."""
        menu, city = self.counter.menu, self.chat.rules.city
        here = [r for r in menu.dataset.restaurants if r.city == city]
        opened = [r for r in here if r.is_open]
        policies = self.counter.policies
        facts = {
            "restaurants": len(here),
            "open_now": len(opened),
            "kinds_open_now": sorted({r.cuisine for r in opened}),
            "other_cities": [c for c in menu.cities if c != city],
            "most_of_one_dish_in_an_order": policies.most_of_one_dish,
            "minutes_to_change_or_cancel": policies.change_minutes,
            "asks_twice_above_rupees": policies.ask_again_above,
        }
        self.numbers |= {n for n in facts.values() if isinstance(n, int)}
        self.numbers.add(len(menu.dataset.restaurants))
        return facts

    def _open_kinds(self) -> dict[str, str]:
        """Every cuisine that is open here, with the honest sentence if nothing there is safe."""
        rules = self.chat.rules
        avoid = rules.avoid | set(self.chat.memory.avoid)
        safe: dict[str, bool] = {}
        for i in self.counter.menu.on_sale(rules.city):
            kind = i.restaurant.cuisine
            safe[kind] = safe.get(kind, False) or is_safe(i.dish, rules.diet, avoid)
        line = self.says["open_but_not_safe"]
        return {k: "" if ok else line.format(kind=k) for k, ok in safe.items()}

    def _before(self) -> list[str]:
        """What was on the screen in this chat, oldest first. The words are in the history."""
        events = []
        for m in self.chat.messages:
            if m.by == "person":
                continue
            for step in m.data("steps") or []:
                if step["tool"] == "place_order" and step["state"] == "done":
                    events.append(f"ordered. {step['label']}")
            if bill := m.data("bill"):
                known = [x for x in bill["lines"] if x["dish_id"] in self.counter.menu.by_id]
                dishes = ", ".join(
                    f"{x['quantity']} x {self.card(x['dish_id']).name} [{x['dish_id']}]"
                    for x in known
                )
                events.append(f"bill: {dishes}, ₹{bill['total']} from {bill['restaurant']}")
            if cards := m.data("dishes"):
                events.append("cards: " + ", ".join(f"{c['name']} ₹{c['price']}" for c in cards))
            if change := m.data("change"):
                what = ", ".join(r["what"] for r in change["rows"])
                events.append(f"profile, {what}: {'saved' if change['done'] else 'asked'}")
        return events[-SHOWN_BEFORE:]

    def _on_screen(self) -> list[dict[str, Any]]:
        """The dishes of the last answer, in order, so "the second one" has a meaning."""
        last = next((x for x in reversed(self.chat.messages) if x.by == "genie"), None)
        cards = (last.data("dishes") if last else None) or []
        earlier = [c for x in self.chat.messages for c in x.data("dishes") or []]
        for c in [*earlier, *cards]:
            dish = DishView.model_validate({k: v for k, v in c.items() if k != "food"})
            self.seen[dish.dish_id] = dish
            self.numbers.add(dish.price)
        return [{k: c[k] for k in ("dish_id", "name", "price", "restaurant")} for c in cards]

    async def think(self, said: str) -> None:
        situation = await self._prepare(said)
        self.numbers |= amounts(said) | {n for n in (self.meaning.max_price,) if n is not None}
        asked_before, self.chat.memory.asked = self.chat.memory.asked, False
        agent, brains = self.genie.agent, self.genie.brains
        if agent is None or brains is None or self.chat.today >= self.genie.per_day:
            await self._without_model()
            return
        answers = [m.text for m in self.chat.messages if m.by == "genie"]
        checker = Checker(
            self.seen,
            self.numbers,
            claims=self.counter.words.claims,
            said_before=sentences(answers[-REPEATS:]),
        )
        checker.really_there = self.really_there
        checker.open_kinds = self._open_kinds()
        self.checker = checker
        careful = needs_care(said, self.counter.words, answers)
        output: list[Any] = [str]
        if not asked_before:
            output.append(ToolOutput(Question, name="ask_one_question"))
        if self._asks_for_an_unknown_restaurant():
            return
        prompt = f"<twiggy>{json.dumps(situation, ensure_ascii=False)}</twiggy>\n{said}"
        question: Question | None = None
        for left in reversed(range(ATTEMPTS)):
            try:
                question = await self._listen(prompt, output, checker, careful=careful)
                break
            except ToolFailed:
                raise
            except Exception as problem:
                # Limits, an outage, or something new in a library: none of it may stop an order.
                reasons = _reasons(problem)
                known = all(isinstance(r, AgentRunError) for r in reasons)
                why = " | ".join(map(_in_short, reasons))
                log.warning("No model could answer. %s", why, exc_info=not known)
                for reason in reasons:
                    brains.give_a_rest(reason)
                if {"ask", "form", "text"} & set(self.parts) or self.cart_changed:
                    break
                if not left or not brains.someone_is_awake():
                    await self._without_model()
                    return
        await self._round_off(checker, question)

    def _asks_for_an_unknown_restaurant(self) -> bool:
        """ "Spice House 7" does not exist. Offers real ones: similar names, then the best."""
        m, rules = self.meaning, self.chat.rules
        if not m.similar_restaurants or m.restaurants or m.foods or m.cuisines:
            return False
        options = self.offers.places(first={r.id for r in m.similar_restaurants})
        question = self.says["no_such_restaurant"].format(city=rules.city)
        self.show("ask", {"question": question, "yes": None, "options": options})
        self.chat.memory.asked = True
        return True

    async def _listen(
        self, prompt: str, output: list[Any], checker: Checker, *, careful: bool
    ) -> Question | None:
        """Runs the model, says what holds true, and stops as soon as nothing is left to say."""
        agent, brains = self.genie.agent, self.genie.brains
        if agent is None or brains is None:
            raise RuntimeError("There is no model")
        question: Question | None = None
        calls: dict[str, str] = {}
        answered = 0
        wants_food = bool(self.meaning.foods or self.meaning.cuisines)
        # "A dosa and a gulab jamun" may take the model two steps.
        several = bool(set(self.do.text.casefold().split()) & self.counter.words.as_well)
        try:
            with capture_run_messages() as messages:
                async with agent.run_stream_events(  # type: ignore[var-annotated]
                    prompt,
                    model=brains.choose(careful=careful),
                    deps=self,
                    output_type=output,
                    message_history=_history(self.chat),
                    usage_limits=UsageLimits(request_limit=5),
                ) as events:
                    event: Any
                    async for event in events:
                        checker.no_questions = checker.cart_changed = self.cart_changed
                        # "I am allergic to egg, show me a dosa": code told the first half.
                        about_food = wants_food or self.looked
                        checker.silent = "ask" in self.parts or (self.code_told and not about_food)
                        piece = ""
                        if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                            for sentence in checker.rest():
                                self.say(sentence)
                            piece = event.part.content
                        elif isinstance(event, PartDeltaEvent) and isinstance(
                            event.delta, TextPartDelta
                        ):
                            piece = event.delta.content_delta
                        elif isinstance(event, FunctionToolCallEvent):
                            if answered == len(calls):  # The next step of the model.
                                calls.clear()
                                answered = 0
                            calls[event.tool_call_id] = event.part.tool_name
                        elif isinstance(event, FunctionToolResultEvent):
                            answered += 1
                        elif isinstance(event, AgentRunResultEvent) and isinstance(
                            event.result.output, Question
                        ):
                            question = event.result.output
                        for sentence in checker.add(piece):
                            self.say(sentence)
                        done = answered == len(calls) and self._all_told(calls)
                        told = self.code_told and not (wants_food and "ask" not in self.parts)
                        if calls and done and (told or (self.explained and not several)):
                            break  # Another call would only cost a second to say nothing.
            for sentence in checker.rest():
                self.say(sentence)
        finally:
            self._count(messages)
        return question

    async def _round_off(self, checker: Checker, question: Question | None) -> None:
        """What code adds after the last word of the model: cards, the bill, or our own question."""
        if checker.dropped:
            log.info("Dropped what nothing backs: %s", " / ".join(checker.dropped))
        if checker.repeated and not self.parts.keys() - {"steps"} and not self.cart_changed:
            self.say(checker.repeated[0])
        if self.cart_changed and ("ask" in self.parts or "form" in self.parts):
            # One question at a time. The bill can wait.
            self.suggest("Show my bill")
        elif question and not self.cart_changed:
            await self._ask(question)
        elif self.cart_changed:
            await self.bill("bill" if "text" not in self.parts else None)
        elif "ask" not in self.parts and (not self.code_told or self.looked):
            self._show_mentioned(checker.mentioned, dropped=bool(checker.dropped))

    @staticmethod
    def _all_told(calls: dict[str, str]) -> bool:
        return all(name in CODE_TELLS or name == "add_to_cart" for name in calls.values())

    async def _ask(self, question: Question) -> None:
        """Only offers answers that lead somewhere, each with a picture of what is there."""
        self.chat.memory.asked = True
        avoid = {"also_avoid": self.chat.memory.avoid} if self.chat.memory.avoid else {}
        looks = await asyncio.gather(
            *(
                self.use(
                    "search_restaurants",
                    {"query": self.without(o), "limit": 1, **avoid},
                    quiet=True,
                )
                for o in question.options
            )
        )
        options = []
        for text, (answer, _) in zip(question.options, looks, strict=True):
            if answer.get("restaurants"):
                dish_id = answer["restaurants"][0]["dishes"][0]["dish_id"]
                options.append({"text": text, "food": self.counter.menu.by_id[dish_id].food})
        if len(options) < 2:
            options = self._starters()
        self.show("ask", {"question": question.question, "yes": None, "options": options})

    def _starters(self) -> list[dict[str, Any]]:
        ideas = self.genie.ideas(self.counter, self.chat.rules)
        return [i.model_dump() for i in ideas]

    def _show_mentioned(self, mentioned: list[str], *, dropped: bool = False) -> None:
        if "order" in self.parts:
            return
        # Words without a dish mean that Genie offers none, for example "It is steamed".
        silent = "text" not in self.parts
        searched = any(s["tool"] == "search_restaurants" for s in self.steps)
        mentioned = [i for i in mentioned if i not in self.in_cart]
        chosen = mentioned or (self.found[:SHOWN] if searched and silent else [])
        self.offer([self.seen[i] for i in chosen if i in self.seen])
        if silent:
            nothing = "not_sure" if dropped else "which"
            self._say_what_was_found() if chosen else self.say_line(nothing)

    def _say_what_was_found(self) -> None:
        if not self.not_there:
            self.say_line("near" if self.near else "found")
        elif self._say_why_not():
            self.say_line("closest")
        else:
            self.say_line("near")

    def _say_why_not(self) -> bool:
        """The real reason why nobody brings what was asked for, if it is one of safety."""
        reasons = [r.removeprefix("contains ").replace("tree nut", "nuts") for r in self.hidden]
        if not self.not_there or not reasons:
            return False
        self.say_line("not_safe", why=", ".join(reasons))
        return True

    def _never_silent_about_it(self) -> None:
        """Whatever the model said or left out, the person learns that it is not there."""
        text = str(self.parts.get("text", {}).get("text", ""))
        if not self.not_there or "bill" in self.parts or "ask" in self.parts or says_no(text):
            return
        if self._say_why_not() and "dishes" not in self.parts and self.found:
            self.say_line("closest")
            self.offer([self.seen[i] for i in self.found[:SHOWN]])

    async def _without_model(self) -> None:
        """Still useful, just less charming."""
        if self.has_cart and read_answer(self.do.text, self.counter.words):
            await self.bill("bill")
            return
        if self.found:
            self.offer([self.seen[i] for i in self.found[:SHOWN]])
            self._say_what_was_found()
        elif self.steps and not self._say_why_not():
            self.say_line("nothing")
        elif self.steps:
            pass
        else:
            self.say_line("resting")
            question = self.says["which"]
            self.show("ask", {"question": question, "yes": None, "options": self._starters()})

    def _count(self, messages: list[ModelMessage]) -> None:
        for m in messages:
            # The history has no usage, only answers from this turn do.
            if not isinstance(m, ModelResponse) or not m.model_name:
                continue
            self.cost.calls += 1
            self.cost.model = m.model_name
            self.cost.tokens_in += m.usage.input_tokens
            self.cost.tokens_out += m.usage.output_tokens
            try:
                self.cost.dollars += m.cost().total_price
            except LookupError:
                log.debug("No price known for %s", m.model_name)

    # ---------- one message, from start to end ----------

    async def run(self) -> None:
        started = time.perf_counter()
        try:
            await self._answer()
            self._if_nothing_else()
            self._never_silent_about_it()
            self._tell_what_nobody_can_check()
            if "next" not in self.parts and "ask" not in self.parts:
                if "bill" in self.parts:
                    self.suggest("Make it two", "Something cheaper", "Less spicy")
                elif "dishes" in self.parts:
                    self.suggest("Cheaper", "Faster", "Something else")
            if self.chat.memory.language is not Language.ENGLISH:
                self.show("language", self.chat.memory.language)
        except ToolFailed:
            log.exception("Genie could not finish")
            self.say("Something broke in my kitchen. Nothing was ordered. Please try again.")
        self.cost.milliseconds = round((time.perf_counter() - started) * 1000)

    async def _answer(self) -> None:
        do, waiting, words = self.do, self.chat.memory.open, self.counter.words
        if do.text:
            memory = self.chat.memory
            memory.language = language_of(do.text, words, memory.language)
        if do.answer is not None:
            await self._button(do.answer, waiting)
            return
        if waiting is not None and not do.private:
            answer = None if waiting.passed else read_answer(do.text, words, waiting.kind)
            if answer is None and self._orders_this_bill(waiting):
                answer = True
            if answer and do.unsure:
                await self._ask_again(waiting)
                return
            if answer is not None:
                await self.answered(answer, waiting)
                return
        # Only a yes right after the question counts. Anything else in between closes it.
        was_last = waiting is not None and not waiting.passed
        if waiting is not None:
            waiting.passed = True
        if do.dish_id:
            await self.tapped(do.dish_id)
        elif do.change:
            await self.errands.change(do.change, chosen=True)
        elif do.again:
            await self.errands.again(do.again)
        elif do.private is Private.PASSWORD:
            self.show("hidden", True)
            await self.errands.show(Page.PASSWORD)
        elif do.private is Private.SECRET:
            self.show("hidden", True)
            self.say_line("secret")
        elif do.private is Private.ADDRESS and (do.address or not self._wants_food()):
            await self.errands.address(do.address)
        elif await self._command():
            pass
        elif waiting is not None and waiting.kind == "order" and self._sounds_like_yes():
            await self.bill("bill")
        else:
            await self.think(do.text)
            self._if_nothing_else()
            self._keep_the_bill(waiting, was_last)

    def _if_nothing_else(self) -> None:
        if self.if_nothing_else and not self.parts.keys() & {"bill", "dishes", "ask"}:
            self.say_line(self.if_nothing_else)
        self.if_nothing_else = ""

    async def _ask_again(self, waiting: Open) -> None:
        """Nobody should pay because they thought aloud."""
        if waiting.kind == "order":
            await self.bill("take_your_time")
            return
        last = next((m for m in reversed(self.chat.messages) if m.by == "genie"), None)
        for kind in ("change", "form", "order", "ask"):
            if last and (shown := last.data(kind)):
                self.show(kind, shown)
        self.say_line("take_your_time")

    async def _command(self) -> bool:
        """What code can do without a model, if the message is nothing else."""
        command = read_command(self.do.text, self.counter.words)
        if command and await self.errands.command(command):
            return True
        if size := read_size(self.do.text, self.counter.words):
            return await self.offers.size(size)
        return await self._how_many()

    async def _how_many(self) -> bool:
        """ "Make it 1000", or a number after the question about the budget."""
        wanted = read_quantity(self.do.text, self.counter.words)
        if wanted is None:
            return False
        last = next((m for m in reversed(self.chat.messages) if m.by == "genie"), None)
        ask = last.data("ask") if last else None
        if ask and any("budget" in (o.get("change") or {}) for o in ask["options"]):
            await self.errands.change(AccountChange(budget=wanted), chosen=True)
            return True
        return await self.offers.quantity(wanted)

    def _keep_the_bill(self, waiting: Open | None, was_last: bool) -> None:
        """A question such as "is it healthy?" should not make the bill go away."""
        last = next((m for m in reversed(self.chat.messages) if m.by == "genie"), None)
        bill = last.data("bill") if last else None
        still_good = waiting and waiting.until and waiting.until > datetime.now(UTC) + STILL_GOOD
        said = self.parts.get("text", {}).get("text", "")
        if (
            waiting is self.chat.memory.open
            and waiting is not None
            and was_last
            and bill
            and still_good
            and not self.parts.keys() - {"steps", "text"}
            and "?" not in said
        ):
            self.show("bill", bill)
            waiting.passed = False

    def _wants_food(self) -> bool:
        """ "Bring a dosa to my address" is about the dosa."""
        reader = self.counter.searcher.reader
        return bool(reader.read(self.do.text[:LONGEST_TEXT], self.chat.rules.city).foods)

    async def _button(self, yes: bool, waiting: Open | None) -> None:
        question = self.do.question
        if waiting is not None and waiting.id == question:
            await self.answered(yes, waiting)
        elif yes and waiting is not None and waiting.confirmation_id == question:
            # The bill again, not the question that came after it.
            await self._place(waiting.model_copy(update={"asked_twice": False}))
        elif yes and self.do.edited is not None:
            # An older form. Its text is shown again, because the city may be another one now.
            await self.errands.address(self.do.edited)
        elif yes:
            # The button of an older bill. The server knows if that bill is still good.
            await self._place(Open(kind="order", confirmation_id=question))
        else:
            self.say_line("no_order")

    def _orders_this_bill(self, waiting: Open) -> bool:
        """ "Order it" names what should happen, so it still means the bill a moment later.

        A lonely "yes" may be the answer to something else by then.
        """
        words = self.counter.words
        good = waiting.kind == "order" and waiting.until and waiting.until > datetime.now(UTC)
        return bool(good) and read_command(self.do.text, words) == "order_now"

    def _sounds_like_yes(self) -> bool:
        """ "Looks good", or a yes that comes too late. The person then sees the bill again."""
        words, memory = self.counter.words, self.chat.memory
        return not memory.asked and (
            read_answer(self.do.text, words) is True or only_polite(self.do.text, words)
        )


async def _told(turn: Turn, errand: Awaitable[None]) -> str:
    """Our own code does the errand and talks about it. The model only learns that it is over."""
    await errand
    turn.code_told = True
    return SAID


async def change_order(ctx: RunContext[Turn], action: ForTheOrder) -> str:
    """For the order that was just placed.

    start_cooking: the kitchen should begin now instead of waiting. hold: the person wants to change
    something but has not said what; the kitchen waits. go_on: they want no change after all.
    To add, swap or remove a dish, use add_to_cart with change_order_id instead.
    """
    return await _told(ctx.deps, ctx.deps.errands.for_the_order(action, by_model=True))


async def repeat_order(ctx: RunContext[Turn], order_id: str | None = None) -> str:
    """Put all dishes of an earlier order into the cart again. Without an id, of the last one."""
    return await _told(ctx.deps, ctx.deps.errands.again(order_id))


async def empty_cart(ctx: RunContext[Turn]) -> str:
    """Take everything out of the cart. The app asks first."""
    return await _told(ctx.deps, ctx.deps.errands.empty())


async def show_bill(ctx: RunContext[Turn]) -> str:
    """The person wants to order what is in the cart, or to see it. The app then waits for a yes."""
    return await _told(ctx.deps, ctx.deps.errands.bill())


async def show(ctx: RunContext[Turn], page: Page) -> str:
    """Put something about this person or the app on the screen.

    me: the whole profile with name, email, diet, allergies and address. orders: earlier orders,
    payments and refunds. assistants: AI apps that may order, their keys, and connecting a new one.
    changes: who changed what in the account. restaurants: all restaurants here by name, and how
    many there are. friends: a link, so that friends add their own dishes to this cart, each checked
    against their own allergies. help: only for "what can you do?".
    The others open a place to change exactly that, for when no new value was said: address, name,
    city, diet, allergies, budget, password, sign_out, delete_account.
    """
    return await _told(ctx.deps, ctx.deps.errands.show(page))


async def change_account(ctx: RunContext[Turn], change: AccountChange) -> str:
    """Change the saved profile, when the person says the new value.

    The app does it, and asks for a yes where that is needed. For the address use show.
    """
    return await _told(ctx.deps, ctx.deps.errands.change(change))


ERRANDS: list[Tool[Turn]] = [
    Tool(change_order, sequential=True),
    Tool(repeat_order, sequential=True),
    Tool(empty_cart, sequential=True),
    Tool(show_bill, sequential=True),
    Tool(show, sequential=True),
    Tool(change_account, sequential=True),
]


class Genie:
    def __init__(self, engine: AsyncEngine, mcp: MCPServer, settings: Settings) -> None:
        self.engine = engine
        self._mcp = mcp
        self.lines = load_lines()
        self.sayings = load_sayings(self.lines)
        self.per_day = settings.genie_messages_per_day
        self.watch = WeatherWatch(settings.weather_url)
        self.agent: Agent[Turn, Any] | None = None
        self._google = google_brains(settings)
        self.brains: Brains | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self, model: Model | None = None) -> None:
        """Takes the names, texts and schemas of the tools from the MCP server itself."""
        self.brains = Brains([model], []) if model else self._google
        if self.brains is None:
            self.agent = None
            return
        offered = {t.name: t for t in await self._mcp.list_tools()}

        def tool(name: str) -> Tool[Turn]:
            async def call(ctx: RunContext[Turn], **arguments: Any) -> str:
                return await ctx.deps.for_the_model(name, arguments)

            schema = _slim(offered[name].input_schema)
            return Tool.from_schema(
                call, name, offered[name].description, schema, takes_ctx=True, sequential=True
            )

        self.agent = Agent(
            self.brains.choose(careful=False),
            deps_type=Turn,
            instructions=self.lines.instructions.strip(),
            tools=[*(tool(name) for name in FOR_THE_MODEL), *ERRANDS],
            # The thinking counts as well, so a small limit would cut answers off.
            model_settings=ModelSettings(temperature=0.4, max_tokens=4000),
            retries=1,
        )

    async def answer(
        self, person: Person, counter: Counter, chat: Chat, do: Do
    ) -> AsyncIterator[Part]:
        """The answer goes on and is saved even if the person closes the page halfway."""
        out: asyncio.Queue[Part | None] = asyncio.Queue()
        task = asyncio.create_task(self._work(person, counter, chat, do, out))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        while (part := await out.get()) is not None:
            yield part

    async def _work(
        self,
        person: Person,
        counter: Counter,
        chat: Chat,
        do: Do,
        out: asyncio.Queue[Part | None],
    ) -> None:
        # Our MCP server learns who is asking in the same way as from a bearer token.
        who = AccessToken(
            token="",
            client_id=person.name,
            scopes=[],
            subject=str(person.id),
            claims={"door": person.door.value, "key": person.key},
        )
        auth_context_var.set(AuthenticatedUser(who))
        parts: list[Part] = []
        cost = Cost()
        try:
            async with Client(self._mcp) as tools:
                turn = Turn(self, person, counter, chat, do, tools, out)
                await turn.run()
            parts, cost = list(turn.parts.values()), turn.cost
            if "text" in turn.parts:
                out.put_nowait({"type": "text-end", "id": "text"})
            out.put_nowait(
                {
                    "type": "message-metadata",
                    "messageMetadata": cost.model_dump(mode="json"),
                }
            )
        except Exception:
            log.exception("Genie failed")
            out.put_nowait({"type": "error", "errorText": "Genie could not answer. Try again."})
        finally:
            await finish(self.engine, person, chat, parts, cost)
            out.put_nowait(None)

    async def weather(self, counter: Counter, city: str) -> Weather | None:
        return await self.watch.over(city, counter.menu.centres)

    def ideas(self, counter: Counter, rules: Rules, weather: Weather | None = None) -> list[Idea]:
        """First ideas that fit this hour and this weather, and find something for this person."""
        ideas: dict[str, Idea] = {}
        sky = self.lines.skies.get(weather.sky) if weather else None
        texts = [*(sky.starters if sky else []), *self.lines.meal(datetime.now(UTC)).starters]
        for text in texts:
            look = Search(city=rules.city, diet=rules.diet, avoid=rules.avoid, text=text)
            found = counter.searcher.search(look).restaurants
            if found:
                # Two words for the same picture would look like a mistake.
                food = found[0].dishes[0].food
                ideas.setdefault(food, Idea(text=text, food=food))
        return list(ideas.values())[:IDEAS]

    def right_now(
        self,
        counter: Counter,
        rules: Rules,
        weather: Weather | None,
        had: Collection[str] = (),
        now: datetime | None = None,
    ) -> RightNow | None:
        """One safe dish for this hour and this weather. The same until the next meal."""
        now = (now or datetime.now(UTC)).astimezone(INDIA)
        meal = self.lines.meal(now)
        sky = self.lines.skies.get(weather.sky) if weather else None
        luck = random.Random(f"{now:%Y-%m-%d} {meal.hello} {rules.city}")  # noqa: S311
        best: tuple[tuple[int, bool, float], Item] | None = None
        for item in counter.menu.on_sale(rules.city):
            fits = SKY_COUNTS * (sky is not None and item.food in sky.foods)
            fits += HOUR_COUNTS * (item.food in meal.foods)
            chance = luck.uniform(0, 1)
            if not fits or not is_safe(item.dish, rules.diet, rules.avoid):
                continue
            score = (fits, item.food not in had, item.dish.rating + chance)
            if best is None or score > best[0]:
                best = score, item
        if best is None:
            return None
        (fits, _, _), item = best
        because = sky if sky is not None and fits >= SKY_COUNTS else None
        why = because.why if because else meal.why
        if weather:
            why = why.format(city=rules.city, degrees=weather.feels_like)
        km = counter.menu.travel_km(rules.city)
        return RightNow(
            why=why,
            sky=weather.sky if weather and because else None,
            dish=counter.explorer.card(item, km),
        )

    async def usual(self, counter: Counter, rules: Rules, orders: Sequence[Order] = ()) -> Usual:
        """A greeting, a dish for right now, and the ideas that come first because of the last
        orders."""
        weather = await self.weather(counter, rules.city)
        first = []
        if orders and orders[0].status in WORKING:
            first.append(Idea(text="Where is my order?", food=None))
        good = next((o for o in orders if o.status != "CANCELLED" and o.lines), None)
        if good:
            line = good.lines[0]
            first.append(Idea(text=f"{line.name.partition(' (')[0]} again", food=line.food))
        had = {line.food for o in orders for line in o.lines}
        now = self.right_now(counter, rules, weather, had)
        ideas = [
            i for i in self.ideas(counter, rules, weather) if now is None or i.food != now.dish.food
        ]
        return Usual(
            hello=self.lines.meal(datetime.now(UTC)).hello,
            weather=weather,
            now=now,
            starters=[*first, *ideas][: IDEAS if now else IDEAS + 1],
        )


def _reasons(problem: BaseException) -> list[BaseException]:
    """If every model failed, each has its own reason."""
    if isinstance(problem, BaseExceptionGroup):
        return [r for one in problem.exceptions for r in _reasons(one)]
    return [problem]


def _in_short(problem: BaseException) -> str:
    if isinstance(problem, ModelHTTPError):
        body = problem.body if isinstance(problem.body, dict) else {}
        error = body.get("error", body)
        why = error.get("message") if isinstance(error, dict) else None
        return f"{problem.model_name}: {problem.status_code} {str(why or '')[:200]}"
    return f"{type(problem).__name__}: {str(problem)[:200]}"


def _slim(schema: dict[str, Any]) -> dict[str, Any]:
    """Without what the app decides: a model that cannot see an argument cannot misuse it."""
    fields = {k: v for k, v in schema["properties"].items() if k != "start_new_cart"}
    if "start_new_cart" not in schema["properties"]:
        return {**schema, "properties": fields}
    why = {
        "type": "string",
        "description": "One warm sentence for the person: why this dish fits what they want. In "
        "their language, with the id in brackets in place of the name. The app shows it above "
        "the bill, so write nothing after this call",
    }
    needed = [*schema.get("required", []), "why"]
    return {**schema, "properties": {**fields, "why": why}, "required": needed}


def _clean(answer: Any) -> Any:
    """Empty and private fields only cost tokens and attention."""
    if isinstance(answer, dict):
        return {
            k: _clean(v)
            for k, v in answer.items()
            if k not in PRIVATE and v not in (None, [], {}, "", False)
        }
    return [_clean(v) for v in answer] if isinstance(answer, list) else answer


def _without_what_code_tells(answer: dict[str, Any]) -> dict[str, Any]:
    """Our own sentence says what no menu has data about. Twice would be too much."""
    notes = answer.get("notes")
    if not notes:
        return answer
    return answer | {"notes": [n for n in notes if not n.startswith("The menu has no data")]}


def _short(answer: dict[str, Any]) -> str:
    return json.dumps(_clean(answer), ensure_ascii=False)


def _card(counter: Counter, dish_id: str) -> DishView:
    item = counter.menu.by_id[dish_id]
    km = {item.restaurant.id: counter.menu.km_from(item.restaurant, None)}
    return dish_view(counter.explorer.card(item, km))


def _history(chat: Chat) -> list[ModelMessage]:
    """Only the words of both sides. Old results would be out of date and cost tokens."""
    history: list[ModelMessage] = []
    for message in chat.messages:
        ask = message.data("ask")
        text = " ".join(filter(None, (message.text, ask["question"] if ask else "")))
        if message.private:
            text = "(a private message that you cannot see)"
        if not text:
            continue
        if message.by == "person":
            history.append(ModelRequest(parts=[UserPromptPart(text)]))
        elif history:
            history.append(ModelResponse(parts=[TextPart(text)]))
    return history


def _now(order: dict[str, Any]) -> str:
    """In plain words, so that a model does not have to guess what a status means."""
    if order["on_hold"]:
        return "On hold: the kitchen waits for a change. Nobody is cooking."
    if seconds := order["can_change_for_seconds"]:
        return (
            f"Nobody is cooking yet. The kitchen waits {seconds} seconds more, so the person can "
            "still change or cancel it, or start the cooking now with change_order."
        )
    can = "It can still be cancelled." if order["can_cancel"] else "It can not be cancelled."
    return f"The kitchen has started. No more changes. {can}"


def _label(tool: str, answer: dict[str, Any], arguments: dict[str, Any]) -> str:
    """One line of the trace that a person can read."""
    if "error" in answer:
        return str(answer["message"]).split(". ")[0]
    match tool:
        case "search_restaurants":
            hidden = sum(answer["hidden_for_safety"].values())
            close = sum(len(r["dishes"]) for r in answer["near_matches"])
            matches = answer["matches"]
            what = f"{matches} safe dishes" if matches else f"No exact match, {close} close ones"
            return f"{what}, {hidden} hidden for you" if hidden else what
        case "get_menu":
            return f"{answer['restaurant']}: {len(answer['dishes'])} dishes for you"
        case "add_to_cart" | "view_cart":
            return f"In the cart: ₹{answer['total']}"
        case "preview_order":
            return f"Bill checked: ₹{answer['total']}"
        case "place_order":
            return f"Ordered from {answer['restaurant']}"
        case "cancel_order":
            return f"₹{answer['refunded']} back"
        case _:
            return f"{answer['restaurant']}: {answer['status'].replace('_', ' ').lower()}"
