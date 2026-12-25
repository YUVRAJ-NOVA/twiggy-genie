"""Genie as the person's right hand: orders in progress, the profile, and what stays private."""

from typing import Any

import httpx2 as httpx
import pytest
from people import test_user
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from test_genie import CHEAP, Model, Talk, add, model  # noqa: F401

from twiggy.db import session_scope
from twiggy.errands import Page
from twiggy.genie import load_lines
from twiggy.honest import read_command
from twiggy.main import app
from twiggy.private import Private, listen, read_private
from twiggy.understand import load_words

pytestmark = pytest.mark.anyio
WORDS = load_words()


@pytest.fixture
async def talk(client: httpx.AsyncClient, model: Model) -> Talk:  # noqa: F811
    token = await test_user(client, budget=500, allergens=["peanut"])
    return Talk(client, token)


async def order(talk: Talk) -> str:
    bill = (await talk.send(dish_id=CHEAP.id))["bill"]
    placed = await talk.send(answer=True, question=bill["confirmation_id"])
    return str(placed["order"]["order_id"])


async def newest(talk: Talk) -> dict[str, Any]:
    found: dict[str, Any] = (await talk.get("/api/orders"))[0]
    return found


# ---------- orders ----------


async def test_start_cooking_really_starts(talk: Talk, model: Model) -> None:  # noqa: F811
    await order(talk)
    assert (await newest(talk))["can_change"]
    answer = await talk.say("please start cooking")
    assert "starts now" in answer["text"]
    assert not (await newest(talk))["can_change"], "the kitchen has it"
    assert model.asked == [], "a plain command needs no model"


async def test_where_is_my_order_tells_the_truth(talk: Talk, model: Model) -> None:  # noqa: F811
    """The model once said "the kitchen is already on it" while it was waiting."""
    await order(talk)
    model.script = [[("track_order", {})], "The kitchen is already on it!"]
    answer = await talk.say("how is my dinner doing")
    assert "has not started cooking" in answer["text"]
    assert "already on it" not in answer["text"]
    assert len(model.asked) == 1, "code answers, so a second call would be wasted"
    assert answer["cost"]["calls"] == 1
    assert "Nobody is cooking yet" in model.asked[0][0]
    assert "Start cooking now" in answer["next"]


async def test_a_model_cannot_start_the_kitchen_without_a_yes(
    talk: Talk,
    model: Model,  # noqa: F811
) -> None:
    await order(talk)
    model.script = [[("change_order", {"action": "start_cooking"})]]
    asked = await talk.say("how long until they begin?")
    assert asked["ask"]["yes"]
    assert (await newest(talk))["can_change"]
    await talk.send(answer=True, question=asked["ask"]["yes"])
    assert not (await newest(talk))["can_change"]


async def test_hold_then_change_then_a_new_bill(talk: Talk, model: Model) -> None:  # noqa: F811
    first = await order(talk)
    held = await talk.say("change my order")
    assert "What should I change" in held["text"]
    assert (await newest(talk))["on_hold"]
    model.script = [add(CHEAP.id, 2), "Two then."]
    bill = (await talk.say("make it two"))["bill"]
    assert bill["difference"] == CHEAP.price
    done = await talk.say("yes")
    assert done["order"]["order_id"] == first, "the same order, not a second one"
    assert "changed" in done["text"]
    assert (await newest(talk))["total"] == 2 * CHEAP.price


async def test_keep_it_as_it_was(talk: Talk) -> None:
    await order(talk)
    await talk.say("hold my order")
    answer = await talk.say("keep it as it was")
    assert not (await newest(talk))["on_hold"]
    assert "has not started cooking" in answer["text"]


async def test_the_same_again(talk: Talk) -> None:
    old = await order(talk)
    again = await talk.say("order the same again")
    assert again["bill"]["lines"][0]["dish_id"] == CHEAP.id
    assert len(await talk.get("/api/orders")) == 1, "only a bill, no order"
    await talk.say("empty my cart")
    assert "empty now" in (await talk.say("yes"))["text"]
    assert (await talk.send(again=old))["bill"]


async def test_emptying_asks_first(talk: Talk) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("clear my cart")
    assert (await talk.get("/api/cart"))["lines"], "still there before the yes"
    await talk.say("no")
    assert (await talk.get("/api/cart"))["lines"]


async def test_nothing_to_do_without_an_order(talk: Talk) -> None:
    for said in ("start cooking", "track my order", "cancel my order", "same again"):
        assert "no order yet" in (await talk.say(said))["text"], said


# ---------- the profile ----------


async def test_moving_to_another_city(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [[("change_account", {"change": {"city": "delhi"}})]]
    asked = await talk.say("I have moved to Delhi")
    assert asked["change"]["rows"] == [{"what": "city", "from": "Pune", "to": "Delhi"}]
    assert (await talk.get("/api/me"))["city"] == "Pune", "not before the yes"
    moved = await talk.say("haan")
    assert (await talk.get("/api/me"))["city"] == "Delhi"
    assert moved["form"]["kind"] == "address", "a new city needs an address"


async def test_the_city_question_from_the_screenshot(talk: Talk, model: Model) -> None:  # noqa: F811
    for said in ("what is my current city by the way", "can u change my city"):
        answer = await talk.say(said)
        assert "Pune" in answer["ask"]["question"]
        assert {"city": "Mumbai"} in [o["change"] for o in answer["ask"]["options"]]
    assert model.asked == []
    asked = await talk.send(change={"city": "Mumbai"})
    assert asked["ask"]["yes"], "a tap also moves only after a yes"


async def test_a_city_without_twiggy(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [[("change_account", {"change": {"city": "Jaipur"}})]]
    answer = await talk.say("move me to Jaipur")
    assert "do not deliver in Jaipur" in answer["text"]
    assert answer["ask"]["options"]


async def test_safer_is_instant_and_less_safe_needs_a_yes(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [[("change_account", {"change": {"avoid": ["egg"]}})]]
    saved = await talk.say("I am allergic to egg, remember no egg")
    assert saved["change"]["done"]
    assert (await talk.get("/api/me"))["allergens"] == ["egg", "peanut"]

    model.script = [[("change_account", {"change": {"allow": ["peanut"], "diet": "nonveg"}})]]
    asked = await talk.say("peanuts are fine now and I eat meat")
    assert not asked["change"]["done"]
    assert (await talk.get("/api/me"))["allergens"] == ["egg", "peanut"]
    await talk.say("yes")
    me = await talk.get("/api/me")
    assert (me["allergens"], me["diet"]) == (["egg"], "nonveg")


async def test_a_model_cannot_save_what_nobody_said(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [[("change_account", {"change": {"avoid": ["egg"], "budget": 100}})]]
    asked = await talk.say("something nice please")
    assert asked["ask"]["yes"]
    me = await talk.get("/api/me")
    assert (me["allergens"], me["budget"]) == (["peanut"], 500)


async def test_a_smaller_budget_is_instant_a_larger_one_is_not(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [[("change_account", {"change": {"budget": 300}})]]
    await talk.say("my limit is ₹300 now")
    assert (await talk.get("/api/me"))["budget"] == 300
    model.script = [[("change_account", {"change": {"budget": 900}})]]
    await talk.say("make it 900")
    assert (await talk.get("/api/me"))["budget"] == 300
    await talk.say("yes")
    assert (await talk.get("/api/me"))["budget"] == 900
    await talk.send(change={"no_budget": True})
    await talk.say("yes")
    assert (await talk.get("/api/me"))["budget"] is None


async def test_a_profile_that_changed_since_the_question(talk: Talk, model: Model) -> None:  # noqa: F811
    asked = await talk.send(change={"city": "Mumbai"})
    first = asked["ask"]["yes"]
    answer = await talk.client.patch(
        "/api/me",
        json={"city": "Delhi", "leaving": {"city": "Pune"}},
        headers={"Authorization": f"Bearer {talk.token}"},
    )
    assert answer.status_code == 200
    await talk.send(answer=True, question=first)
    assert (await talk.get("/api/me"))["city"] == "Delhi"


async def test_the_history_says_that_it_was_genie(talk: Talk) -> None:
    await talk.send(change={"avoid": ["soy"]})
    assert (await talk.get("/api/history"))[0]["by"] == "Genie"


# ---------- what stays private ----------


async def test_an_address_never_reaches_the_model(talk: Talk, model: Model) -> None:  # noqa: F811
    form = await talk.say("change my address to Flat 12, Rose Villa, Baner")
    assert form["form"]["value"] == "Flat 12, Rose Villa, Baner"
    assert (await talk.get("/api/me"))["address"] is None, "not before the person saves it"
    question = form["form"]["id"]
    await talk.send(answer=True, question=question, edited="Flat 14, Rose Villa, Baner")
    assert (await talk.get("/api/me"))["address"] == "Flat 14, Rose Villa, Baner"

    model.script = ["Sure."]
    await talk.say("tell me a food joke")
    assert "Rose Villa" not in model.heard
    assert "private message" in model.heard


async def test_an_address_as_the_next_message(talk: Talk, model: Model) -> None:  # noqa: F811
    assert (await talk.say("change my address"))["form"]["value"] == ""
    form = await talk.say("Rose Villa near the lake")
    assert form["form"]["value"] == "Rose Villa near the lake"
    await talk.say("yes")
    assert (await talk.get("/api/me"))["address"] == "Rose Villa near the lake"
    assert model.asked == []


async def test_a_wish_is_not_an_address(talk: Talk, model: Model) -> None:  # noqa: F811
    """ "Make my limit 800" once became the address."""
    assert (await talk.say("change my address"))["form"]["kind"] == "address"
    model.script = [[("change_account", {"change": {"budget": 800}})]]
    answer = await talk.say("make my limit 800")
    assert "form" not in answer
    assert answer["change"]["rows"][0]["what"] == "budget"


async def test_an_address_in_another_city_moves_too(talk: Talk) -> None:
    form = await talk.say("my address is 7 Hill Road, Mumbai")
    assert form["form"]["city"] == "Mumbai"
    await talk.say("yes")
    me = await talk.get("/api/me")
    assert (me["city"], me["address"]) == ("Mumbai", "7 Hill Road, Mumbai")


@pytest.mark.parametrize(
    ("said", "hidden"),
    [
        ("my password is hunter2", "hunter2"),
        ("password: correcthorse", "correcthorse"),
        ("pay with 4111 1111 1111 1111 please", "4111"),
        ("use my key twg_abcdefghijklmnop", "abcdefgh"),
    ],
)
async def test_secrets_are_never_saved(
    talk: Talk,
    model: Model,  # noqa: F811
    engine: AsyncEngine,
    said: str,
    hidden: str,
) -> None:
    answer = await talk.say(said)
    assert "Never" in answer["text"]
    assert model.asked == []
    async with session_scope(engine) as session:
        kept = await session.scalar(text("SELECT string_agg(parts::text, '') FROM chat_messages"))
    assert hidden not in str(kept)


async def test_a_model_gets_no_private_facts(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.send(change={"avoid": ["soy"]})
    model.script = [[("show", {"page": "me"})]]
    answer = await talk.say("what do you have about me in your books")
    assert answer["page"] == {"page": "me"}
    assert "peanut" not in model.heard


async def test_a_search_does_not_tell_the_model_why_dishes_are_hidden(
    talk: Talk,
    model: Model,  # noqa: F811
) -> None:
    model.script = [[("get_menu", {"restaurant_id": CHEAP.restaurant_id})], "Take the first one."]
    answer = await talk.say("show me any sweet dish")
    assert "hidden for you" in answer["steps"][0]["label"], "the person does see it"
    assert "peanut" not in model.heard.split("instructions=")[0].lower().replace("peanut-", "")


# ---------- the word lists ----------


def test_every_command_and_page_has_an_answer() -> None:
    lines = load_lines()
    other = {"start_cooking", "hold", "go_on", "track", "cancel_order", "again"}
    other |= {"empty_cart", "checkout", "order_now", "cheaper", "faster", "milder"}
    other |= {"something_else", "about_genie", "thanks", "discount"}
    for name in WORDS.commands:
        assert name in other or Page(name)
    forms = {Page.ADDRESS, Page.NAME, Page.RESTAURANTS}
    choices = {Page.CITY, Page.DIET, Page.ALLERGIES, Page.BUDGET}
    for page in set(Page) - forms - choices:
        assert f"page_{page}" in lines.says


def test_commands_are_unique_and_never_mean_food() -> None:
    meant: dict[tuple[str, ...], str] = {}
    for name, phrases in WORDS.commands.items():
        for phrase in phrases:
            core = WORDS.core(phrase.split())
            assert core, phrase
            assert meant.setdefault(core, name) == name, phrase
    for food in (
        "I want biryani",
        "start with a soup",
        "help me choose dinner",
        "my order",
        "pizza",
    ):
        assert read_command(food, WORDS) is None, food


@pytest.mark.parametrize(
    ("said", "address"),
    [
        ("Flat 4B Sunrise is my new address", "Flat 4B Sunrise"),
        ("address ko Flat 9 Lake View karo", "Flat 9 Lake View"),
        ("what is my address?", None),
        ("my address is wrong", None),
        ("is my address correct", None),
    ],
)
def test_reading_an_address(said: str, address: str | None) -> None:
    read = read_private(said, WORDS)
    assert (read.kind, read.address) == (Private.ADDRESS, address)


def test_a_phone_number_is_not_a_card() -> None:
    assert read_private("call me on 9876543210", WORDS).kind is None


async def test_food_after_the_address_question_is_food(client: httpx.AsyncClient) -> None:
    counter = await app.state.kitchen.open()
    reader = counter.searcher.reader
    for said in ("paneer biryani please", "track my order", "under 300 rupees"):
        assert listen(said, reader, WORDS, waiting_for_address=True).kind is None, said
