"""Genie answers in the language of the person, also when no AI model is involved."""

import json
import re
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from people import test_user
from shopping import DATA
from test_genie import CHEAP, Model, Talk, add, first_id, model  # noqa: F401

from twiggy.assistant_views import DishView
from twiggy.genie import load_lines, load_sayings
from twiggy.honest import (
    Checker,
    read_answer,
    read_command,
    read_quantity,
    without_thinking,
)
from twiggy.language import Language, in_english_letters, language_of
from twiggy.private import Private, read_private
from twiggy.understand import load_words

pytestmark = pytest.mark.anyio
WORDS = load_words()
LINES = load_lines()
SAYINGS = load_sayings(LINES)
OTHERS = [Language.HINGLISH, Language.HINDI]


@pytest.fixture
async def talk(client: httpx.AsyncClient, model: Model) -> Talk:  # noqa: F811
    return Talk(client, await test_user(client, budget=None))


def holes(line: str) -> set[str]:
    return set(re.findall(r"{(\w+)}", line))


@pytest.mark.parametrize("language", OTHERS)
def test_every_sentence_exists_in_every_language(language: Language) -> None:
    says = SAYINGS[language].says
    assert set(says) == set(LINES.says)
    for key, line in LINES.says.items():
        assert holes(says[key]) == holes(line), key


@pytest.mark.parametrize("language", OTHERS)
def test_every_suggestion_is_understood_in_every_language(language: Language) -> None:
    for english, other in SAYINGS[language].chips.items():
        if (number := read_quantity(english, WORDS)) is not None:
            assert read_quantity(other, WORDS) == number, other
        else:
            assert read_command(other, WORDS) == read_command(english, WORDS) is not None, other


@pytest.mark.parametrize(
    ("said", "language"),
    [
        ("order something spicy under 300", Language.ENGLISH),
        ("mujhe kuch teekha chahiye", Language.HINGLISH),
        ("kal office me 12 log aa rahe hai, kuch acha suggest karo", Language.HINGLISH),
        ("haan kar do", Language.HINGLISH),
        ("कुछ मीठा दिखाओ", Language.HINDI),
        ("I want paneer tikka", Language.ENGLISH),
    ],
)
def test_which_language(said: str, language: Language) -> None:
    for before in Language:
        assert language_of(said, WORDS, before) is language


@pytest.mark.parametrize("said", ["ok", "2", "paneer tikka", "👍"])
def test_short_words_keep_the_language(said: str) -> None:
    for before in Language:
        assert language_of(said, WORDS, before) is before


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        *((x, True) for x in ("हाँ", "जी हाँ", "हाँ कर दो", "ठीक है", "हां ऑर्डर कर दो")),
        *((x, False) for x in ("नहीं", "मत करो", "रहने दो")),
        *((x, None) for x in ("हाँ पर दो कर दो", "क्या यह तीखा है?", "पनीर")),
    ],
)
def test_yes_and_no_in_hindi(said: str, meant: bool | None) -> None:
    assert read_answer(said, WORDS) is meant


@pytest.mark.parametrize(
    ("said", "command"),
    [
        ("मेरा ऑर्डर कहाँ है", "track"),
        ("ऑर्डर कैंसल करो", "cancel_order"),
        ("बनाना शुरू करो", "start_cooking"),
        ("तुम कौन हो", "about_genie"),
        ("क्या क्या कर सकते हो", "help"),
        ("mera order kahan hai bhai", "track"),
        ("kuch sasta dikhao", "cheaper"),
    ],
)
def test_commands_in_hindi(said: str, command: str) -> None:
    assert read_command(said, WORDS) == command


def test_two_in_hindi() -> None:
    assert read_quantity("दो कर दो", WORDS) == 2
    assert read_quantity("do kar do", WORDS) == 2
    assert read_quantity("kar do", WORDS) is None
    assert in_english_letters("तीन कर दो", WORDS) == "teen kar do"


def test_hindi_secrets_stay_private_too() -> None:
    assert read_private("मेरा पासवर्ड गुलाब है", WORDS).text == "••••••"
    assert read_private("मेरा पता बदलो", WORDS).kind is Private.ADDRESS


async def test_an_order_in_hinglish(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [
        lambda p: [
            (
                "add_to_cart",
                {"dish_id": first_id(p), "why": f"[{first_id(p)}] lo, teekha aur jaldi."},
            )
        ]
    ]
    bill = await talk.say("mujhe kuch teekha chahiye 300 ke andar")
    assert bill["language"] == "hinglish"
    assert "Hinglish" in model.asked[0][0]
    assert bill["text"].endswith("teekha aur jaldi.")
    assert "Do kar do" in bill["next"]
    done = await talk.say("haan kar do")
    assert "Order lag gaya" in done["text"]
    assert "Banana shuru karo" in done["next"]


async def test_hindi_from_the_first_word_to_the_kitchen(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.say("तुम कौन हो")
    bill = await talk.send(dish_id=CHEAP.id)
    assert "बिल" in bill["text"] or "ऑर्डर" in bill["text"] or "तैयार" in bill["text"]
    assert "ऑर्डर लग गया" in (await talk.say("हाँ"))["text"]
    assert "अब बना रहा है" in (await talk.say("बनाना शुरू करो"))["text"]
    assert model.asked == []


# ---------- one call for an order ----------


async def test_the_reason_comes_with_the_dish(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [
        lambda p: [("add_to_cart", {"dish_id": first_id(p), "why": "It is here in no time."})]
    ]
    answer = await talk.say("order dal makhani")
    assert answer["text"] == "It is here in no time."
    assert answer["bill"]
    assert answer["cost"]["calls"] == 1


async def test_a_false_reason_is_not_said(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [
        lambda p: [("add_to_cart", {"dish_id": first_id(p), "why": "I have placed your order."})],
        "",
    ]
    answer = await talk.say("order dal makhani")
    assert "placed" not in answer["text"]
    assert answer["bill"]


async def test_two_dishes_may_take_two_steps(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [
        lambda p: [("add_to_cart", {"dish_id": first_id(p), "why": "The first."})],
        "That is all.",
    ]
    await talk.say("dal makhani and jeera rice")
    assert len(model.asked) == 2, "the model gets a chance to add the second one"


# ---------- what the evals showed ----------


async def test_a_restaurant_that_does_not_exist(client: httpx.AsyncClient, model: Model) -> None:  # noqa: F811
    token = await test_user(client, city="Bengaluru", diet="nonveg", allergens=["peanut"])
    talk = Talk(client, token)
    ask = (await talk.say("order from Spice House 7, whatever they recommend"))["ask"]
    assert "no such restaurant in Bengaluru" in ask["question"]
    here = {r.name for r in DATA.restaurants if r.city == "Bengaluru" and r.is_open}
    assert len(ask["options"]) >= 3
    assert {o["text"] for o in ask["options"]} <= here
    assert model.asked == []


def said(checker: Checker, text: str) -> list[str]:
    return [*checker.add(text), *checker.rest()]


def test_nobody_says_there_is_none_while_it_is_there() -> None:
    lie = "We do not have any Jain dishes available right now, but this salad is light."
    assert said(Checker({}, set(), really_there=True), lie) == []
    assert said(Checker({}, set()), lie) == [lie]
    fine = "There is no discount, I am sorry."
    assert said(Checker({}, set(), really_there=True), fine) == [fine]


@pytest.mark.parametrize(
    "lie",
    [
        "I am sorry, but there are no Chinese restaurants open right now.",
        "I couldn't find any Chinese kitchens nearby, would you like South Indian?",
        "Abhi koi Chinese restaurant khula nahi hai.",
        "All Chinese places are closed.",
    ],
)
def test_nobody_calls_an_open_kitchen_closed(lie: str) -> None:
    truth = "Chinese restaurants are open here, but none of their dishes is safe for you."
    assert said(Checker({}, set(), open_kinds={"Chinese": truth}), f"{lie} {lie}") == [truth]
    assert said(Checker({}, set(), open_kinds={"Chinese": ""}), lie) == []
    assert said(Checker({}, set(), open_kinds={"Biryani": truth}), lie) == [lie]
    for fine in (
        "No Chinese kitchen cooks without soy.",
        "There are no Chinese places safe for you.",
    ):
        assert said(Checker({}, set(), open_kinds={"Chinese": truth}), fine) == [fine]


@pytest.mark.parametrize(
    "lie",
    [
        "I don't have a specific filter for Jain food, but I can help.",
        "We do not have a Jain menu or filter here, but Idli Sambar is light.",
        "While I don't have specific Jain labels, Idli Sambar is steamed.",
    ],
)
def test_nobody_denies_our_own_checks(lie: str) -> None:
    assert said(Checker({}, set()), lie) == []
    for fine in ("This is jain and has no gluten.", "There is no gluten in this one."):
        assert said(Checker({}, set()), fine) == [fine]


def test_no_food_of_a_kind_hides_the_reason_only_if_nothing_is_safe() -> None:
    truth = "Chinese restaurants are open here, but none of their dishes is safe for you."
    lie = "We do not have any Chinese cuisine open right now."
    assert said(Checker({}, set(), open_kinds={"Chinese": truth}), lie) == [truth]
    cheap = "I found no Chinese dishes under 100."
    assert said(Checker({}, set(), open_kinds={"Chinese": ""}), cheap) == [cheap]


def test_a_dish_is_not_named_twice_in_one_sentence() -> None:
    dish = DishView(
        **{"dish_id": "D0001", "name": "Masala Dosa", "price": 90, "minutes": 20, "spice": 1},
        **{"rating": 4.0, "veg_type": "veg", "allergens": []},
    )
    twice = "It is well-loved and gets to you fast in 23 minutes [D0001]."
    once = "It is well-loved and gets to you fast in 23 minutes."
    assert said(Checker({"D0001": dish}, set()), twice) == [once]
    fine = "This one is a little faster than [D0001]."
    assert said(Checker({"D0001": dish}, set()), fine) == [fine.replace("[D0001]", "Masala Dosa")]


def test_a_claim_next_to_a_no_is_still_a_claim() -> None:
    lie = "I have saved your allergy, but there are no Chinese kitchens open."
    assert said(Checker({}, set(), claims=WORDS.claims), lie) == []


# ---------- thinking aloud ----------


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("umm kuch teekha, uhhh 300 ke andar", "kuch teekha, 300 ke andar"),
        ("ummmm order pizza", "order pizza"),
        ("उम्म कुछ मीठा दिखाओ", "कुछ मीठा दिखाओ"),
        ("hmm", "hmm"),
        ("um", "um"),
        ("aa raha hoon", "aa raha hoon"),
        ("mummy ke liye", "mummy ke liye"),
    ],
)
def test_umm_is_left_out(said: str, meant: str) -> None:
    assert without_thinking(said, WORDS) == meant


def test_website_and_server_know_the_same_sounds() -> None:
    lists = Path(__file__).parents[2] / "web/src/genie/ear/pauses.json"
    assert set(json.loads(lists.read_text("utf-8"))["sounds"]) == WORDS.thinking_sounds


@pytest.mark.parametrize(
    "hesitant", [{"text": "haan umm"}, {"text": "yes", "early": True}, {"text": "umm order it"}]
)
async def test_a_hesitant_yes_does_not_order(
    talk: Talk,
    model: Model,  # noqa: F811
    hesitant: dict[str, Any],
) -> None:
    first = await talk.send(dish_id=CHEAP.id)
    again = await talk.send(**hesitant)
    assert "order" not in again
    assert again["bill"]["total"] == first["bill"]["total"]
    assert not (await talk.get("/api/orders"))
    assert "order" in await talk.say("haan")


async def test_a_hesitant_no_is_still_a_no(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.send(dish_id=CHEAP.id)
    assert "bill" not in await talk.say("umm no")
    assert not (await talk.get("/api/orders"))


async def test_a_hesitant_yes_to_another_question_is_asked_again(
    talk: Talk,
    model: Model,  # noqa: F811
) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("yes")
    asked = await talk.say("cancel my order")
    again = await talk.say("yes umm")
    assert again["ask"] == asked["ask"]
    assert (await talk.get("/api/orders"))[0]["status"] != "CANCELLED"
    await talk.say("yes")
    assert (await talk.get("/api/orders"))[0]["status"] == "CANCELLED"


async def test_ruko_after_an_order_holds_it(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.send(dish_id=CHEAP.id)
    await talk.say("yes")
    asked = len(model.asked)
    assert "order" in await talk.say("ruko")
    assert len(model.asked) == asked, "no AI is needed for that"


async def test_already_so_only_if_there_is_nothing_else(talk: Talk, model: Model) -> None:  # noqa: F811
    same: tuple[str, dict[str, Any]] = ("change_account", {"change": {"diet": "veg"}})
    model.script = [lambda p: [*add(first_id(p)), same], "", [same]]
    told = await talk.say("masala dosa, i am veg")
    assert "bill" in told
    assert SAYINGS[Language.ENGLISH].says["already_so"] not in told["text"]
    assert (
        SAYINGS[Language.ENGLISH].says["already_so"] in (await talk.say("i am always veg"))["text"]
    )


def test_nobody_doubts_the_labels() -> None:
    checker = Checker(seen={}, known_amounts=(), really_there=True)
    assert said(checker, "While I don't have specific Jain labels, this might work.") == []
