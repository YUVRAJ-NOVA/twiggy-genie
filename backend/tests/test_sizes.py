"""Every dish of the dataset can be found and chosen, with its size and its own price."""

import httpx2 as httpx
import pytest
from shopping import DATA
from test_genie import Model, Talk
from test_genie import model as model
from test_genie import talk as talk

from twiggy.dataset import Allergen
from twiggy.honest import read_size
from twiggy.main import app
from twiggy.menu import Menu, Size, food_name, size_of
from twiggy.policies import Policies
from twiggy.safety import Diet, is_safe
from twiggy.search import Limit, Search, Searcher
from twiggy.understand import Reader, load_words

pytestmark = pytest.mark.anyio

WORDS = load_words()
POLICIES = Policies()
MENU = Menu(DATA, POLICIES.travel_speed_kmh)
SEARCHER = Searcher(MENU, Reader(MENU, WORDS), POLICIES)


def find(text: str, city: str = "Pune", diet: Diet = Diet.NONVEG, **more: object) -> list[str]:
    ask = Search.model_validate({"city": city, "diet": diet, "text": text, **more})
    return [d.id for r in SEARCHER.search(ask).restaurants for d in r.dishes]


# ---------- the whole dataset ----------


async def test_the_menus_show_all_3000_dishes(client: httpx.AsyncClient) -> None:
    seen: dict[str, dict[str, object]] = {}
    for r in DATA.restaurants:
        menu = (await client.get(f"/api/menu/{r.id}?city={r.city}&diet=nonveg")).json()
        shown = ("name", "city", "cuisine", "rating", "open_hours", "price_band", "is_open")
        assert {k: menu[k] for k in shown} == {k: getattr(r, k) for k in shown}
        assert "description" not in menu, "some of them hold instructions for an AI"
        seen |= {d["id"]: d for f in menu["foods"] for d in f["choices"]}
    assert len(seen) == len(DATA.dishes) == 3000
    for dish in DATA.dishes:
        shown = seen[dish.id]
        assert (shown["name"], shown["price"], shown["rating"], shown["spice"]) == (
            *(dish.name, dish.price, dish.rating, dish.spice_level),
        )
        assert shown["allergens"] == sorted(dish.allergens)
        assert shown["size"] == size_of(dish)


def test_show_all_finds_every_dish_of_every_open_kitchen() -> None:
    for city in MENU.cities:
        found = find("", city, restaurants=20, dishes_each=25)
        assert sorted(found) == sorted(i.dish.id for i in MENU.on_sale(city))


def test_a_short_list_does_not_repeat_a_name() -> None:
    for r in SEARCHER.search(Search(city="Pune", diet=Diet.NONVEG)).restaurants:
        names = [d.name for d in r.dishes]
        assert len(names) == len(set(names))


async def test_a_menu_hides_what_is_not_safe_and_says_why(client: httpx.AsyncClient) -> None:
    by_id = MENU.by_id
    for r in DATA.restaurants[:40]:
        menu = (await client.get(f"/api/menu/{r.id}?city={r.city}&diet=veg&avoid=dairy")).json()
        for food in menu["foods"]:
            for d in food["choices"]:
                assert is_safe(by_id[d["id"]].dish, Diet.VEG, {Allergen.DAIRY})
            assert bool(food["choices"]) != bool(food["blocked"])
        prices = [[d["price"] for d in f["choices"]] for f in menu["foods"]]
        assert prices == [sorted(p) for p in prices]


async def test_a_dish_leads_to_its_own_kitchen(client: httpx.AsyncClient) -> None:
    dish = DATA.dishes[0]
    menu = (await client.get(f"/api/menu/{dish.id}?city=Pune&diet=nonveg")).json()
    assert menu["id"] == dish.restaurant_id
    assert (await client.get("/api/menu/R999?city=Pune&diet=veg")).status_code == 404
    assert (await client.get("/api/menu/nonsense?city=Pune&diet=veg")).status_code == 422


async def test_a_dish_shows_the_other_kitchens(client: httpx.AsyncClient) -> None:
    for item in MENU.on_sale("Delhi")[::40]:
        url = f"/api/menu/{item.dish.id}?city=Delhi&diet=nonveg&avoid=dairy"
        others = (await client.get(url)).json()["elsewhere"]
        kitchens = {
            i.restaurant.id
            for i in MENU.on_sale("Delhi")
            if i.food == item.food and is_safe(i.dish, Diet.NONVEG, {Allergen.DAIRY})
        } - {item.restaurant.id}
        assert {MENU.by_id[d["id"]].restaurant.id for d in others} == kitchens
        assert {d["food"] for d in others} <= {item.food}


async def test_all_120_restaurants_can_be_found(client: httpx.AsyncClient) -> None:
    seen = []
    for city in MENU.cities:
        cards = (await client.get(f"/api/restaurants?city={city}&diet=jain&avoid=dairy")).json()
        is_open = [c["is_open"] for c in cards]
        assert is_open == sorted(is_open, reverse=True), "closed ones come last"
        for c in cards:
            safe = [
                i.dish
                for i in MENU.items
                if i.restaurant.id == c["id"] and is_safe(i.dish, Diet.JAIN, {Allergen.DAIRY})
            ]
            assert c["dishes"] == len(safe)
            assert bool(c["pictures"]) == bool(safe)
        seen += [c["id"] for c in cards]
    assert sorted(seen) == [r.id for r in DATA.restaurants]


# ---------- words ----------


@pytest.mark.parametrize(
    ("said", "size"),
    [
        *(("large masala dosa", "large"), ("masala dosa large", "large")),
        *(("bada masala dosa", "large"), ("masala dosa in a big size", "large")),
        *(("बड़ा मसाला डोसा", "large"), ("masala dosa combo", "combo")),
        *(("special chaat under 200", "special"), ("masala dosa", None)),
        *(("something special", None), ("not large masala dosa", None)),
    ],
)
def test_sizes_in_a_search(said: str, size: str | None) -> None:
    result = SEARCHER.search(Search(city="Pune", diet=Diet.VEG, text=said))
    assert result.understood.size == size
    assert result.understood.unknown_words == []
    assert result.matches
    if size:
        assert {MENU.by_id[d.id].size for r in result.restaurants for d in r.dishes} == {size}


def test_the_size_grows_with_the_letters() -> None:
    """While someone types "lar", the dosas must not vanish."""
    for typed in ("masala dosa lar", "masala dosa larg", "masala dosa spec"):
        found = SEARCHER.search(Search(city="Pune", diet=Diet.VEG, text=typed, typing=True))
        assert found.matches, typed
        assert found.understood.unknown_words == []


def test_a_missing_size_is_said_and_the_same_food_offered() -> None:
    checked = 0
    for city in MENU.cities:
        for food, name in MENU.foods.items():
            sizes = {i.size for i in MENU.on_sale(city) if i.food == food}
            for size in set(Size) - sizes if sizes else ():
                result = SEARCHER.search(Search(city=city, diet=Diet.NONVEG, text=f"{size} {name}"))
                assert result.matches == 0
                assert Limit.SIZE in {c.limit for c in result.change_one_limit}
                near = {d.food for r in result.alternatives for d in r.dishes}
                assert food in near, (city, size, name)
                checked += 1
    assert checked


@pytest.mark.parametrize(
    ("said", "size"),
    [
        *(("make it large", "large"), ("large", "large"), ("bada kar do", "large")),
        *(("i want the combo", "combo"), ("special wala do", "special")),
        *(("make it large and spicy", None), ("something special", None), ("not large", None)),
        *(("large masala dosa", None), ("make it two", None), ("kuch special dikhao", None)),
    ],
)
def test_only_the_size(said: str, size: str | None) -> None:
    assert read_size(said, WORDS) == size


# ---------- Genie ----------


def _pair(has: bool) -> tuple[str, Size]:
    """A dish in Pune, and a size that its kitchen has or has not."""
    for item in MENU.on_sale("Pune"):
        if item.dish.veg_type != "veg" or item.size is not None:
            continue
        here = {
            i.size
            for i in MENU.on_sale("Pune")
            if i.food == item.food and i.restaurant.id == item.restaurant.id
        }
        for size in Size:
            if (size in here) is has:
                return item.dish.id, size
    raise AssertionError("no such dish")


async def test_make_it_another_size(talk: Talk, model: Model) -> None:
    dish_id, size = _pair(has=True)
    await talk.send(dish_id=dish_id)
    await talk.say("make it two")
    answer = await talk.say(f"make it {size}")
    [line] = answer["bill"]["lines"]
    chosen, before = MENU.by_id[line["dish_id"]], MENU.by_id[dish_id]
    assert (chosen.size, line["quantity"]) == (size, 2)
    assert (chosen.food, chosen.restaurant.id) == (before.food, before.restaurant.id)
    assert answer["bill"]["total"] >= 2 * chosen.dish.price
    again = await talk.say(f"make it {size}")
    assert again["bill"]["lines"][0]["dish_id"] == line["dish_id"]
    assert str(size) in again["text"]
    assert (await talk.get("/api/orders")) == []
    assert model.asked == [], "code does this without a model"


async def test_a_size_that_the_kitchen_does_not_have(talk: Talk, model: Model) -> None:
    dish_id, size = _pair(has=False)
    await talk.send(dish_id=dish_id)
    answer = await talk.say(f"make it {size}")
    assert MENU.by_id[dish_id].restaurant.name in answer["text"]
    assert "bill" not in answer
    for card in answer.get("dishes", []):
        assert MENU.by_id[card["dish_id"]].food == MENU.by_id[dish_id].food
    cart = await talk.get("/api/cart")
    assert [x["dish_id"] for x in cart["lines"]] == [dish_id], "nothing changed by itself"
    assert model.asked == []


async def test_an_assistant_can_ask_for_a_size(client: httpx.AsyncClient) -> None:
    counter = await app.state.kitchen.open()
    found = counter.searcher.search(Search(city="Pune", diet=Diet.VEG, text="large rasmalai"))
    names = {d.name for r in found.restaurants for d in r.dishes}
    assert names == {"Rasmalai (Large)"}
    assert food_name(counter.menu.by_id[found.restaurants[0].dishes[0].id].dish) == "Rasmalai"
