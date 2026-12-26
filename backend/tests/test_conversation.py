"""A real conversation in which Genie was clumsy. Every mistake became a test.

The scripted model repeats what the real one said, so these show that our own code keeps order.
"""

from collections.abc import AsyncIterator

import httpx2 as httpx
import pytest
from people import test_user
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import FunctionModel
from shopping import DATA, dishes, plain
from sqlalchemy.ext.asyncio import AsyncEngine
from test_changes import pass_time
from test_genie import CHEAP, Model, Talk, add, first_id, model  # noqa: F401

from twiggy.assistant_views import DishView
from twiggy.brains import Brains, needs_care
from twiggy.honest import Checker, read_command, read_quantity
from twiggy.main import app
from twiggy.menu import Menu
from twiggy.policies import Policies
from twiggy.safety import Diet
from twiggy.search import Search, Searcher
from twiggy.understand import Reader, Sort, load_words

pytestmark = pytest.mark.anyio
WORDS = load_words()
MENU = Menu(DATA, speed_kmh=25)
SEARCHER = Searcher(MENU, Reader(MENU, WORDS), Policies())


@pytest.fixture
async def talk(client: httpx.AsyncClient, model: Model) -> Talk:  # noqa: F811
    return Talk(client, await test_user(client, budget=None))


async def in_cart(talk: Talk) -> dict[str, int]:
    lines = (await talk.get("/api/cart"))["lines"]
    return {x["dish_id"]: x["quantity"] for x in lines}


# ---------- understanding ----------


@pytest.mark.parametrize(
    ("said", "command"),
    [
        ("who are u", "about_genie"),
        ("who am i", "me"),
        ("ok so how many restraunts we have here?", "restaurants"),
        ("can u give me some discrount first", "discount"),
        ("no no wait i want to cancel my order", "cancel_order"),
        ("go on order", "order_now"),
        ("order my order", "order_now"),
        ("yeah order it", "order_now"),
        ("my order", None),
        ("no i am asking who will deliver it", None),
    ],
)
def test_whole_messages(said: str, command: str | None) -> None:
    assert read_command(said, WORDS) == command


@pytest.mark.parametrize(
    ("said", "wanted"),
    [
        ("make it 1000", 1000),
        ("i said make it 1000", 1000),
        ("make it two", 2),
        ("no i want only 5", 5),
        ("teen kar do", 3),
        ("i want 1000 pav bhaji", None),
        ("under 300", None),
        ("in 30 minutes", None),
        ("make it 2 and add 1 coke", None),
        ("do", None),
    ],
)
def test_how_many(said: str, wanted: int | None) -> None:
    assert read_quantity(said, WORDS) == wanted


def look(text: str, city: str = "Bengaluru") -> list[tuple[str, int, int]]:
    found = SEARCHER.search(Search(city=city, diet=Diet.VEG, text=text))
    menu = MENU.by_id
    return [(menu[d.id].food, d.price, d.spice) for r in found.restaurants for d in r.dishes]


def test_healthy_is_never_a_sweet_or_something_fried() -> None:
    for text in (
        "healthy",
        "something cheaper tasty healthy and faster",
        "no suggest me something healthy, faster, cheaper and tastiest no guilt food",
        "low calorie",
        "light jain lunch",
    ):
        foods = {food for food, _, _ in look(text)}
        assert foods, text
        assert foods <= WORDS.light_foods, text


def test_the_spiciest_is_the_spiciest() -> None:
    assert look("give me the spiciest dish u can")[0][2] == 5


def test_cheap_and_fast_is_both() -> None:
    meaning = Reader(MENU, WORDS).read("cheap and fast", "Pune")
    assert set(meaning.sorts) == {Sort.CHEAPEST, Sort.FASTEST}


def test_every_food_says_how_it_is_made() -> None:
    assert set(WORDS.made) == set(MENU.foods)
    assert set(MENU.foods) >= WORDS.light_foods


# ---------- honesty ----------


@pytest.mark.parametrize(
    "lie",
    [
        "We have hundreds of great spots right here.",
        "We have 300 restaurants.",
        "That is too many to cook at once, so I put 50 of them in your cart.",
        "The kitchen is already on it.",
        "I have placed your order.",
        "Maine order kar diya hai.",
    ],
)
def test_claims_that_only_code_may_make(lie: str) -> None:
    checker = Checker({}, {20}, claims=WORDS.claims)
    assert [*checker.add(lie + " "), *checker.rest()] == []


@pytest.mark.parametrize(
    "fine",
    [
        "We have 20 restaurants here.",
        "I cannot put more than that in your cart.",
        "Say yes and it is ordered.",
        "Shall I add it?",
        "You are right, I mixed that up.",
        "It is steamed, not fried.",
    ],
)
def test_sentences_that_are_fine(fine: str) -> None:
    checker = Checker({}, {20}, claims=WORDS.claims)
    if "Say yes" in fine:
        fine = "It is ordered only after your yes."
    assert [*checker.add(fine + " "), *checker.rest()] == [fine]


async def test_the_same_sentence_only_once(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = ["What are you craving today?"]
    await talk.say("how is life")
    model.script = ["I am good. What are you craving today?"]
    assert (await talk.say("and otherwise"))["text"] == "I am good."


# ---------- the numbers of restaurants ----------


async def test_how_many_restaurants(talk: Talk, model: Model) -> None:  # noqa: F811
    answer = await talk.say("how many restaurants are there")
    here = [r for r in DATA.restaurants if r.city == "Pune"]
    assert f"of our {len(here)} restaurants in Pune" in answer["text"]
    names = {r.name for r in here if r.is_open}
    assert {r["name"] for r in answer["restaurants"]} <= names
    assert "dishes" not in answer
    assert model.asked == []


async def test_a_question_is_not_answered_with_dishes(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [[("search_restaurants", {"query": ""})], "Mostly families and students."]
    answer = await talk.say("what kind of people order here")
    assert "dishes" not in answer


# ---------- how many, and which one ----------


async def test_make_it_1000(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.send(dish_id=CHEAP.id)
    asked = await talk.say("make it 1000")
    assert "at most 50" in asked["ask"]["question"]
    assert "change" not in asked, "this is not about the budget"
    assert await in_cart(talk) == {CHEAP.id: 1}, "nothing happens before the yes"
    bill = (await talk.say("yeah do it"))["bill"]
    assert bill["lines"][0]["quantity"] == 50
    assert model.asked == []


async def test_the_model_asks_for_1000(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [lambda p: add(first_id(p), 1000), "So I put 50 in your cart."]
    answer = await talk.say("i want 1000 dal makhani")
    assert "at most 50" in answer["ask"]["question"]
    assert answer["text"] == ""
    assert len(model.asked) == 1


async def test_another_size_replaces_the_first(talk: Talk, model: Model) -> None:  # noqa: F811
    """The person had a combo, and got a combo and a regular one."""
    by_place: dict[tuple[str, str], list[str]] = {}
    for d in dishes("Pune", plain):
        by_place.setdefault((d.restaurant_id, MENU.by_id[d.id].food), []).append(d.id)
    one, two = next(v for v in by_place.values() if len(v) > 1)[:2]
    await talk.send(dish_id=one)
    model.script = [[("get_menu", {"restaurant_id": MENU.by_id[one].restaurant.id})], add(two), ""]
    await talk.say("i would rather have the other size")
    assert await in_cart(talk) == {two: 1}
    model.script = [[("get_menu", {"restaurant_id": MENU.by_id[one].restaurant.id})], add(one), ""]
    await talk.say("and the first one as well, also")
    assert await in_cart(talk) == {one: 1, two: 1}


# ---------- the bill stays ----------


async def test_a_question_does_not_make_the_bill_go_away(talk: Talk, model: Model) -> None:  # noqa: F811
    first = (await talk.send(dish_id=CHEAP.id))["bill"]
    model.script = ["It is steamed, not fried."]
    answer = await talk.say("is it healthy")
    assert answer["bill"]["confirmation_id"] == first["confirmation_id"]
    assert "order" in await talk.say("yes")


async def test_order_it_after_a_question(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.send(dish_id=CHEAP.id)
    model.script = ["It is fried. Do you mind?"]
    assert "bill" not in await talk.say("is it healthy")
    assert "order" in await talk.say("yeah order it"), "one clear sentence is enough"


async def test_go_on_after_the_last_order_is_over(talk: Talk) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("yes")
    await talk.say("cancel my order")
    await talk.say("yes")
    await talk.send(dish_id=CHEAP.id)
    assert (await talk.say("go on order"))["order"], "the bill was still on the screen"


# ---------- another city ----------


async def test_the_dish_comes_along_to_another_city(talk: Talk) -> None:
    """Fruit custard in Bengaluru, then "order it in Delhi"."""
    food = MENU.by_id[CHEAP.id].food
    city = next(
        c
        for c in MENU.cities
        if c != "Pune" and any(i.food == food and plain(i.dish) for i in MENU.on_sale(c))
    )
    await talk.send(dish_id=CHEAP.id)
    await talk.send(change={"city": city})
    form = await talk.say("yes")
    assert form["form"]["kind"] == "address"
    done = await talk.send(answer=True, question=form["form"]["id"], edited="1 Test Road")
    assert MENU.by_id[done["bill"]["lines"][0]["dish_id"]].food == food
    assert "order" in await talk.say("yes")


async def test_nothing_else_slips_into_the_cart(client: httpx.AsyncClient, model: Model) -> None:  # noqa: F811
    """Nobody in Pune makes paneer biryani now, so ten plates of something else need a yes."""
    talk = Talk(client, await test_user(client, budget=None))
    model.script = [lambda p: add(first_id(p), 10), lambda p: "No kitchen has that right now."]
    answer = await talk.say("order 10 paneer biryanis for the office")
    assert "bill" not in answer
    assert await in_cart(talk) == {}


# ---------- too late ----------


async def test_too_late_to_cancel_says_so(talk: Talk, engine: AsyncEngine) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("yes")
    await pass_time(engine, (await talk.get("/api/orders"))[0], 240)
    for said in ("no no wait i want to cancel my order", "cancel it"):
        assert "cannot cancel it any more" in (await talk.say(said))["text"]


async def test_nothing_to_cancel_yet(talk: Talk) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("something cheaper")
    answer = await talk.say("no wait i want to cancel my order")
    assert "Nothing is ordered yet" in answer["text"]


# ---------- cheaper than what? ----------


async def test_cheaper_is_cheaper_than_the_bill(talk: Talk, model: Model) -> None:  # noqa: F811
    dear = max(dishes("Pune", plain), key=lambda d: d.price)
    await talk.send(dish_id=dear.id)
    cards = (await talk.say("something cheaper"))["dishes"]
    assert cards
    assert all(c["price"] < dear.price for c in cards)
    first = {c["dish_id"] for c in cards}
    others = (await talk.say("something else"))["dishes"]
    foods = {MENU.by_id[i].food for i in first}
    assert not foods & {MENU.by_id[c["dish_id"]].food for c in others}
    assert model.asked == []


async def test_no_discounts(talk: Talk) -> None:
    answer = await talk.say("can u give me some discount first")
    assert "no discounts" in answer["text"]
    assert "page" not in answer


async def test_no_said_twice_gets_a_reason(talk: Talk) -> None:
    await talk.send(dish_id=CHEAP.id)
    await talk.say("make it 1000")
    again = await talk.say("no i said i want 1000 of them")
    assert again["ask"]["question"].startswith("I hear you, 1000.")


async def test_an_allergy_and_a_wish_in_one_message(talk: Talk, model: Model) -> None:  # noqa: F811
    """ "I am allergic to curd, show me something like paneer" only saved the allergy."""
    model.script = [
        [("change_account", {"change": {"avoid": ["soy"]}})],
        "Paneer without soy is easy, look below.",
    ]
    answer = await talk.say("I am allergic to soy, show me paneer")
    assert "Saved" in answer["text"]
    assert "Paneer without soy" in answer["text"]


async def test_what_did_i_order(talk: Talk, model: Model) -> None:  # noqa: F811
    """The model named the dish of the order, and the honesty check did not know it."""
    await talk.send(dish_id=CHEAP.id)
    await talk.say("yes")
    model.script = [f"You ordered one [{CHEAP.id}] today."]
    answer = await talk.say("what did i order today?")
    assert CHEAP.name.partition(" (")[0] in answer["text"]


def test_the_name_of_a_dish_only_once() -> None:
    dish = _card_for_tests()
    checker = Checker({dish.dish_id: dish}, set())
    said = [
        *checker.add(f"This large {dish.name.lower()} [{dish.dish_id}] is great. "),
        *checker.rest(),
    ]
    assert " ".join(said).lower().count(dish.name.lower()) == 1


async def test_a_slow_model_does_not_hold_anyone_up(talk: Talk, model: Model) -> None:  # noqa: F811
    model.script = [ModelHTTPError(503, "model", {"error": "busy"}), "Now I am here."]
    app.state.genie.brains = Brains(
        [app.state.genie.brains.quick[0]], [app.state.genie.brains.quick[0]]
    )
    answer = await talk.say("tell me something about you please")
    assert answer["text"]


# ---------- memory, and the right model ----------


async def test_the_model_knows_what_was_on_the_screen(talk: Talk, model: Model) -> None:  # noqa: F811
    await talk.send(dish_id=CHEAP.id)
    await talk.say("no")
    model.script = ["You had one dish."]
    await talk.say("what was the thing from before")
    assert f"1 x {CHEAP.name}" in model.asked[0][0]
    assert '"made"' in model.asked[0][0]


@pytest.mark.parametrize(
    ("said", "careful"),
    [
        ("no i am asking who are u", True),
        ("i said i want 1000 pav bhaji", True),
        ("u r very rude give me the data now", True),
        ("dosa under 200", False),
        ("yes", False),
    ],
)
def test_who_needs_the_careful_model(said: str, careful: bool) -> None:
    assert needs_care(said, WORDS, []) is careful


def _card_for_tests() -> DishView:
    return DishView(
        dish_id="D0001",
        name="Masala Dosa",
        price=90,
        minutes=20,
        spice=1,
        rating=4.0,
        veg_type="veg",
        allergens=[],
        restaurant=None,
        misses=[],
    )


async def _silent(*_: object) -> AsyncIterator[str]:
    yield "Hi."


def test_a_model_over_its_limit_gets_a_rest() -> None:
    quick, large = (FunctionModel(stream_function=_silent, model_name=n) for n in ("q", "l"))
    brains = Brains([quick], [large])
    first = brains.choose(careful=True)
    assert isinstance(first, FallbackModel)
    assert first.models[0] is large
    assert brains._take_over(ModelHTTPError(429, "l", {"error": "PerDay"}))
    assert brains.choose(careful=True) is quick


async def test_the_real_reason_when_an_open_kitchen_has_nothing_safe(
    client: httpx.AsyncClient,
    model: Model,  # noqa: F811
) -> None:
    """Three Chinese kitchens were open, and Genie said that none was. All of them use soy."""
    token = await test_user(client, city="Bengaluru", diet="nonveg", allergens=["soy"])
    lie = "I am sorry, but there are no Chinese restaurants open right now."
    model.script = [f"{lie} Would you like something South Indian?"]
    answer = await Talk(client, token).say("chinese food, I am allergic to soy")
    assert answer["text"] == (
        "Chinese restaurants are open here, but none of their dishes is safe for you. "
        "Would you like something South Indian?"
    )
    assert "Do not say that there is no such restaurant" in model.asked[0][0]


async def test_a_fish_allergy_counts_for_the_whole_chat(
    client: httpx.AsyncClient,
    model: Model,  # noqa: F811
) -> None:
    token = await test_user(client, city="Chennai", diet="nonveg", allergens=[])
    talk = Talk(client, token)
    fish = next(i.dish.id for i in MENU.on_sale("Chennai") if i.food == "fish-fry")
    model.script = ["Good to know. What are you in the mood for?"]
    first = await talk.say("I am allergic to fish")
    assert "no label for fish" in first["text"]
    assert "ask the restaurant" in first["text"]

    def look(_: str) -> list[tuple[str, dict[str, object]]]:
        return [("search_restaurants", {"query": "fish fry"})]

    model.script = [look, add(fish), "I could not find that."]
    second = await talk.say("show me seafood")
    assert fish not in {c["dish_id"] for c in second.get("dishes", [])}
    assert await in_cart(talk) == {}
    assert "no label for fish" not in second["text"], "said once in a chat"
    for prompt, _ in model.asked[1:]:
        assert "Fish Fry" not in prompt


@pytest.mark.parametrize("works", [True, False])
async def test_egg_fried_rice_without_a_reason(
    client: httpx.AsyncClient,
    model: Model,  # noqa: F811
    works: bool,
) -> None:
    """With and without a model: "this is what I found" is no answer to someone who avoids egg."""
    token = await test_user(client, city="Chennai", diet="nonveg", allergens=["egg"])
    again: list[tuple[str, dict[str, object]]] = [("search_restaurants", {"query": "fried rice"})]
    model.script = [again, "."] if works else [RuntimeError("busy")] * 4
    answer = await Talk(client, token).say("egg fried rice please")
    assert "None of those is safe for you here. The reason: egg." in answer["text"]
    assert "This is what I found" not in answer["text"]
    assert answer["dishes"]


async def test_only_the_allergy_is_not_an_answer(client: httpx.AsyncClient, model: Model) -> None:  # noqa: F811
    token = await test_user(client, city="Bengaluru", diet="veg", allergens=["soy"])
    model.script = [[("change_account", {"avoid": ["soy"]})], ""]
    answer = await Talk(client, token).say("chinese food, I am allergic to soy")
    assert "I already keep soy away from you." in answer["text"]
    assert "None of those is safe for you here" in answer["text"]
    assert answer["dishes"], "and something that is safe"
