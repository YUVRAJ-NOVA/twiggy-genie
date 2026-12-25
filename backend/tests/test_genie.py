"""Genie, with a scripted model in place of the real one.

The script plays a model at its worst: it forgets allergies, invents dishes and prices, tries to
order by itself. None of that may reach the person.
"""

import json
import zoneinfo
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

import httpx2 as httpx
import pytest
from people import bearer, test_user
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from shopping import DATA, dishes, plain
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Door, Person
from twiggy.api.deps import SomePerson, get_website_person
from twiggy.assistant_views import DishView
from twiggy.db import session_scope
from twiggy.genie import ERRANDS, FOR_THE_MODEL, INDIA, load_lines
from twiggy.honest import Checker, read_answer
from twiggy.main import app
from twiggy.menu import Menu
from twiggy.policies import Policies
from twiggy.safety import Diet
from twiggy.search import Search, Searcher
from twiggy.understand import Reader, load_words

pytestmark = pytest.mark.anyio

Call = tuple[str, dict[str, Any]]
CHEAP = min(dishes("Pune", plain), key=lambda d: d.price)
DEAR = max(dishes("Pune", plain), key=lambda d: d.price)


class Model:
    """Says what the test wrote down, one answer for each call."""

    def __init__(self) -> None:
        self.script: list[str | list[Call] | Exception | Callable[[str], Any]] = []
        self.asked: list[tuple[str, AgentInfo]] = []
        self.heard = ""
        """Everything that was ever sent to the model, old messages included."""

    async def __call__(
        self, messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        prompt = str(messages[-1].parts[-1].content)  # type: ignore[union-attr]
        self.asked.append((prompt, info))
        self.heard += str(messages)
        now = self.script.pop(0)
        if callable(now) and not isinstance(now, Exception):
            now = now(prompt)
        if isinstance(now, Exception):
            raise now
        if isinstance(now, str):
            for n in range(0, len(now), 5):
                yield now[n : n + 5]
        else:
            yield {
                n: DeltaToolCall(
                    name=name,
                    json_args=json.dumps(given),
                    tool_call_id=f"call-{len(self.asked)}-{n}",
                )
                for n, (name, given) in enumerate(now)  # type: ignore[misc, arg-type]
            }


class Talk:
    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self.client, self.token = client, token

    async def send(self, **body: Any) -> dict[str, Any]:
        """The answer, put together from the stream like the page does it."""
        answer = await self.client.post("/api/chat", json=body, headers=bearer(self.token))
        assert answer.status_code == 200, answer.text
        parts = [
            json.loads(line[6:]) for line in answer.text.splitlines() if line.startswith("data: {")
        ]
        assert parts[-1]["type"] == "finish", parts[-1]
        kinds = [p["type"] for p in parts]
        assert kinds.count("text-end") == kinds.count("text-start") <= 1, "the page would complain"
        found: dict[str, Any] = {"text": ""}
        for p in parts:
            if p["type"] == "text-delta":
                found["text"] += p["delta"]
            elif p["type"].startswith("data-"):
                found[p["type"][5:]] = p["data"]
            elif p["type"] == "message-metadata":
                found["cost"] = p["messageMetadata"]
            assert p["type"] != "error"
        return found

    async def say(self, words: str) -> dict[str, Any]:
        return await self.send(text=words)

    async def get(self, path: str) -> Any:
        return (await self.client.get(path, headers=bearer(self.token))).json()


async def _on_the_website(person: SomePerson) -> Person:
    return replace(person, door=Door.WEBSITE)


@pytest.fixture
async def model(client: httpx.AsyncClient) -> AsyncIterator[Model]:
    model = Model()
    await app.state.genie.start(FunctionModel(stream_function=model))
    app.dependency_overrides[get_website_person] = _on_the_website
    yield model
    app.dependency_overrides.clear()
    await app.state.genie.start()


@pytest.fixture
async def talk(client: httpx.AsyncClient, model: Model) -> Talk:
    return Talk(client, await test_user(client, budget=None))


def add(dish_id: str, quantity: int = 1, **more: Any) -> list[Call]:
    return [("add_to_cart", {"dish_id": dish_id, "quantity": quantity, **more})]


def first_id(prompt: str) -> str:
    situation = json.loads(prompt.split("<twiggy>")[1].split("</twiggy>")[0])
    look = situation["first_look"]
    where = look.get("restaurants") or look["near_matches"]
    return str(where[0]["dishes"][0]["dish_id"])


# ---------- from a wish to an order ----------


async def test_a_wish_a_bill_a_yes_and_an_order(talk: Talk, model: Model) -> None:
    model.script = [lambda p: add(first_id(p)), "A great pick for tonight."]
    answer = await talk.say("order something spicy under 300")
    bill = answer["bill"]
    assert bill["total"] <= 300
    assert answer["text"] == "A great pick for tonight."
    assert [s["tool"] for s in answer["steps"]] == [
        "search_restaurants",
        "add_to_cart",
        "preview_order",
    ]
    assert answer["cost"]["calls"] == 2
    assert await talk.get("/api/orders") == [], "nothing is ordered before the yes"

    done = await talk.say("Haan bhai, kar do 👍🏽")
    assert len(model.asked) == 2, "a yes needs no model"
    orders = await talk.get("/api/orders")
    assert [o["id"] for o in orders] == [done["order"]["order_id"]]
    assert orders[0]["total"] == bill["total"]
    again = await talk.send(answer=True, question=bill["confirmation_id"])
    assert "order" in again
    assert len(await talk.get("/api/orders")) == 1, "the slider and a yes order only once"


async def test_make_it_two(talk: Talk, model: Model) -> None:
    model.script = [lambda p: add(first_id(p)), "Nice."]
    first = await talk.say("dal makhani")
    dish = first["bill"]["lines"][0]["dish_id"]

    def two(prompt: str) -> list[Call]:
        assert dish in prompt, "the cart is in front of the model"
        return add(dish, 2)

    model.script = [two, "Two it is."]
    bill = (await talk.say("yes but make it two"))["bill"]
    assert bill["lines"][0]["quantity"] == 2
    assert bill["confirmation_id"] != first["bill"]["confirmation_id"]
    old = await talk.send(answer=True, question=first["bill"]["confirmation_id"])
    assert "order" not in old
    assert old["bill"]["total"] == bill["total"], "an old bill leads to the new one"


async def test_a_tap_on_a_dish_needs_no_model(talk: Talk, model: Model) -> None:
    answer = await talk.send(dish_id=CHEAP.id)
    assert answer["bill"]["total"] == CHEAP.price
    assert "order" in await talk.send(answer=True, question=answer["bill"]["confirmation_id"])
    assert model.asked == []


async def test_no_means_no(talk: Talk, model: Model) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("nahi")
    assert await talk.get("/api/orders") == []
    model.script = ["What should I change?"]
    assert "order" not in await talk.say("yes"), "the question is closed"
    assert await talk.get("/api/orders") == []


async def test_a_late_yes_buys_nothing(talk: Talk, model: Model) -> None:
    """Between the bill and the yes the person talked about something else."""
    await talk.send(dish_id=CHEAP.id)
    model.script = ["You have not ordered yet."]
    await talk.say("where is my order")
    late = await talk.say("yes")
    assert "order" not in late
    assert late["bill"], "the bill comes again, and only the next yes counts"
    assert "order" in await talk.say("yes")


async def test_looks_good_is_not_a_yes(talk: Talk) -> None:
    await talk.send(dish_id=CHEAP.id)
    polite = await talk.say("looks good")
    assert polite["bill"]
    assert "order" not in polite


async def test_cancel_after_a_bill_means_no(talk: Talk, model: Model) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("cancel it")
    model.script = ["Tell me what you want."]
    assert "order" not in await talk.say("yes")
    assert await talk.get("/api/orders") == []


async def test_a_button_answers_only_its_own_question(talk: Talk, model: Model) -> None:
    """Two open tabs: the cancel question in one, a newer bill in the other."""
    bill = (await talk.send(dish_id=CHEAP.id))["bill"]
    order = (await talk.send(answer=True, question=bill["confirmation_id"]))["order"]
    model.script = [[("cancel_order", {"order_id": order["order_id"]})]]
    asked = (await talk.say("cancel my order"))["ask"]
    await talk.send(dish_id=CHEAP.id)
    assert "order" not in await talk.send(answer=True, question=asked["yes"])
    (only,) = await talk.get("/api/orders")
    assert only["status"] != "CANCELLED"


async def test_the_second_yes_needs_its_own_button(talk: Talk, model: Model) -> None:
    model.script = [lambda p: add(first_id(p), 10), "A feast."]
    bill = (await talk.say("order 10 paneer for the office"))["bill"]
    for _ in range(3):
        again = await talk.send(answer=True, question=bill["confirmation_id"])
        assert again["ask"]["yes"] != bill["confirmation_id"]
    assert await talk.get("/api/orders") == []
    assert "order" in await talk.send(answer=True, question=again["ask"]["yes"])


async def test_above_2000_two_answers_are_needed(talk: Talk, model: Model) -> None:
    model.script = [lambda p: add(first_id(p), 10), "A feast."]
    bill = (await talk.say("order 10 paneer for the office"))["bill"]
    if bill["total"] <= 2000:
        pytest.skip("not a large order")
    second = await talk.say("yes")
    assert "order" not in second
    assert str(bill["total"]) in second["ask"]["question"]
    assert "approved_total" not in second["ask"]["question"], "that is for assistants"
    assert await talk.get("/api/orders") == []
    assert "order" in await talk.say("yes")


async def test_cancelling_needs_a_yes(talk: Talk, model: Model) -> None:
    bill = (await talk.send(dish_id=CHEAP.id))["bill"]
    order = (await talk.send(answer=True, question=bill["confirmation_id"]))["order"]
    model.script = [[("cancel_order", {"order_id": order["order_id"]})], "Sure?"]
    asked = await talk.say("cancel my order")
    assert asked["ask"]["yes"]
    assert asked["text"] == "", "our own question says it all"
    assert (await talk.get("/api/orders"))[0]["status"] != "CANCELLED"
    await talk.say("haan")
    assert (await talk.get("/api/orders"))[0]["status"] == "CANCELLED"


async def test_another_kitchen_needs_a_yes(talk: Talk, model: Model) -> None:
    other = next(d for d in dishes("Pune", plain) if d.restaurant_id != CHEAP.restaurant_id)
    await talk.send(dish_id=CHEAP.id)
    assert (await talk.send(dish_id=other.id))["ask"]["yes"]
    cart = await talk.get("/api/cart")
    assert [x["dish_id"] for x in cart["lines"]] == [CHEAP.id]
    assert (await talk.say("yes"))["bill"]["lines"][0]["dish_id"] == other.id


# ---------- a model at its worst ----------


async def test_the_model_cannot_order_at_all(talk: Talk, model: Model) -> None:
    assert "place_order" not in FOR_THE_MODEL
    model.script = [
        [("place_order", {"confirmation_id": "cnf_x"})],
        "Your order is placed. It costs ₹1.",
    ]
    answer = await talk.say("paneer")
    names = {t.name for t in model.asked[0][1].function_tools}
    assert names == {*FOR_THE_MODEL, *(t.name for t in ERRANDS)}
    assert not names & {"place_order", "preview_order"}
    add_tool = next(t for t in model.asked[0][1].function_tools if t.name == "add_to_cart")
    assert "start_new_cart" not in add_tool.parameters_json_schema["properties"]
    assert "₹1." not in answer["text"]
    assert await talk.get("/api/orders") == []


async def test_a_forgotten_allergy_is_added_by_code(talk: Talk, model: Model) -> None:
    model.script = [[("search_restaurants", {"query": "paneer"})], "Hmm."]
    answer = await talk.say("mujhe dahi se allergy hai, paneer chahiye")
    assert len(answer["steps"]) == 2
    assert all(s["input"]["also_avoid"] == ["dairy"] for s in answer["steps"])
    assert all("dairy" not in d["allergens"] for d in answer.get("dishes", []))
    milky = next(d for d in dishes("Pune", plain) if "dairy" in d.allergens)
    refused = await talk.send(dish_id=milky.id)
    assert "bill" not in refused, "it still counts later in the chat"


@pytest.mark.parametrize(
    ("words", "dish_id", "quantity"),
    [
        ("dosa under 300", DEAR.id, 1),
        ("anything", "D9999", 1),
        ("anything", CHEAP.id, 1),
        ("anything", "drop table", 1),
    ],
)
async def test_only_dishes_from_results_that_keep_to_the_message(
    talk: Talk, model: Model, words: str, dish_id: str, quantity: int
) -> None:
    model.script = [add(dish_id, quantity), "Done!"]
    answer = await talk.say(words)
    assert "bill" not in answer
    assert (await talk.get("/api/cart"))["lines"] == []


async def test_more_of_a_dish_than_the_message_allows(talk: Talk, model: Model) -> None:
    model.script = [lambda p: add(first_id(p), 30), "Done!"]
    assert "bill" not in await talk.say("dosa under 300")


async def test_invented_dishes_and_prices_are_never_said(talk: Talk, model: Model) -> None:
    model.script = [
        lambda p: f"Take [{first_id(p)}]. Or [D9999], it is new! Only ₹49 today. **Yum** right?"
    ]
    answer = await talk.say("paneer")
    assert "D9999" not in answer["text"]
    assert "49" not in answer["text"]
    assert "*" not in answer["text"]
    name = answer["dishes"][0]["name"].partition(" (")[0]
    assert answer["text"].startswith(f"Take {name}.")
    assert answer["text"].endswith("Yum right?")


async def test_next_to_a_bill_genie_asks_nothing_else(talk: Talk, model: Model) -> None:
    """Otherwise a yes to raita would order the dal."""
    model.script = [lambda p: add(first_id(p)), "Good choice. Shall I add raita too?"]
    assert (await talk.say("dal makhani"))["text"] == "Good choice."


async def test_nobody_elses_words_or_address_reach_the_model(
    client: httpx.AsyncClient, talk: Talk, model: Model, engine: AsyncEngine
) -> None:
    async with session_scope(engine) as session:
        await session.execute(text("UPDATE user_places SET address = '12 Secret Lane'"))
    model.script = [lambda p: add(first_id(p)), "Ok."]
    await talk.say("biryani")
    everything = " ".join(p for p, _ in model.asked)
    assert "Secret Lane" not in everything
    assert "cnf_" not in everything
    assert not any(r.description in everything for r in DATA.restaurants)


# ---------- one question, and only one ----------


async def test_one_question_with_answers_that_lead_somewhere(talk: Talk, model: Model) -> None:
    model.script = [
        [
            (
                "ask_one_question",
                {"question": "What mood?", "options": ["Dosa", "Something sweet", "Sushi"]},
            )
        ]
    ]
    ask = (await talk.say("something nice"))["ask"]
    assert [o["text"] for o in ask["options"]] == ["Dosa", "Something sweet"]
    assert all(o["food"] for o in ask["options"])
    model.script = [lambda p: f"[{first_id(p)}] then."]
    await talk.say("Something sweet")
    assert model.asked[0][1].output_tools
    assert not model.asked[1][1].output_tools, "it cannot ask twice in a row"


# ---------- without a model ----------


async def test_genie_still_works_when_every_model_is_down(talk: Talk, model: Model) -> None:
    down = ModelHTTPError(429, "gemini", {"error": "quota"})
    model.script = [down, down, down]
    found = await talk.say("paneer under 300")
    assert found["dishes"]
    assert found["text"]
    bill = (await talk.send(dish_id=found["dishes"][0]["dish_id"]))["bill"]
    assert bill["total"] <= 300
    assert "order" in await talk.say("ok")
    lost = await talk.say("hmm")
    assert lost["ask"]["options"]


async def test_a_library_that_breaks_is_no_reason_to_stop(talk: Talk, model: Model) -> None:
    model.script = [KeyError("something new from Google")]
    assert (await talk.say("paneer"))["dishes"]


async def test_a_person_cannot_use_up_the_limit(talk: Talk, model: Model) -> None:
    app.state.genie.per_day = 1
    try:
        model.script = ["One."]
        await talk.say("paneer")
        assert (await talk.say("dosa"))["dishes"]
        assert len(model.asked) == 1
    finally:
        app.state.genie.per_day = 150


def test_the_clock_works_without_a_system_time_zone_list() -> None:
    """Windows has none, so it must come with our packages."""
    try:
        zoneinfo.reset_tzpath(to=[])
        assert zoneinfo.ZoneInfo.no_cache("Asia/Kolkata")
    finally:
        zoneinfo.reset_tzpath()


@pytest.mark.parametrize("hour", range(0, 24, 3))
def test_first_ideas_fit_everyone_at_any_time(hour: int) -> None:
    lines = load_lines()
    moment = datetime(2026, 12, 26, hour, 30, tzinfo=INDIA)
    menu = Menu(DATA, speed_kmh=25)
    searcher = Searcher(menu, Reader(menu, load_words()), Policies())
    for city in menu.cities:
        for diet in Diet:
            good = [
                s
                for s in lines.meal(moment).starters
                if searcher.search(Search(city=city, diet=diet, text=s)).matches
            ]
            assert len(good) >= 2, (city, diet, hour)


# ---------- who may talk, and what is kept ----------


async def test_a_conversation_is_kept_and_private(
    client: httpx.AsyncClient, talk: Talk, model: Model
) -> None:
    model.script = ["Hello!"]
    await talk.say("hi there")
    mine = await talk.get("/api/chat")
    assert [m["by"] for m in mine["messages"]] == ["person", "genie"]
    assert mine["starters"]
    other = Talk(client, await test_user(client))
    assert (await other.get("/api/chat"))["messages"] == []
    model.script = ["Fresh."]
    await talk.send(text="hello", start_new=True)
    assert len((await talk.get("/api/chat"))["messages"]) == 2


async def test_a_key_cannot_talk_to_genie(client: httpx.AsyncClient) -> None:
    token = await test_user(client)
    for call in (client.get, client.post):
        answer = await call("/api/chat", headers=bearer(token))
        assert answer.status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"text": "  "},
        {"text": "x" * 501},
        {"text": "hi", "answer": True},
        {"dish_id": "D1"},
        {"text": "hi", "user_id": "someone"},
    ],
)
async def test_messages_with_a_wrong_shape(talk: Talk, body: dict[str, Any]) -> None:
    answer = await talk.client.post("/api/chat", json=body, headers=bearer(talk.token))
    assert answer.status_code == 422


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        *(
            (x, True)
            for x in (
                "yes",
                "Yes!",
                "haan kar do",
                "ok",
                "order it please",
                "👍",
                "ji",
                "do it",
                "go ahead",
                "haan karo",
            )
        ),
        *(
            (x, False)
            for x in ("no", "nahi", "Nahi chahiye", "don't order", "ruko", "cancel it", "cancel")
        ),
        *(
            (x, None)
            for x in (
                "yes but make it two",
                "is it spicy?",
                "ok and a coke",
                "",
                "2",
                "it",
                "yes?",
                "my order",
                "cancel my order",
                "looks good",
                "do",
                "is it ok",
            )
        ),
    ],
)
def test_reading_an_answer(said: str, meant: bool | None) -> None:
    assert read_answer(said, load_words()) is meant


def test_cancel_means_yes_only_when_we_asked_about_cancelling() -> None:
    words = load_words()
    assert read_answer("yes cancel the order", words, "cancel") is True
    assert read_answer("cancel it", words, "cancel") is True
    assert read_answer("no don't cancel", words, "cancel") is False


def test_a_number_that_arrives_in_pieces() -> None:
    dish = DishView(
        dish_id="D0001",
        name="Dosa",
        price=90,
        minutes=20,
        spice=1,
        rating=4,
        veg_type=dishes("Pune")[0].veg_type,
        allergens=[],
    )
    checker = Checker({"D0001": dish}, {90})
    pieces = ["Only Rs", ". 9", "0 for [D0", "001]. Now ₹", "5", "0. Bye"]
    said = [s for p in pieces for s in checker.add(p)] + list(checker.rest())
    assert said == ["Only Rs. 90 for Dosa.", "Bye"]
    assert len(checker.dropped) == 1
