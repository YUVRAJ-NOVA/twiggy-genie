from itertools import product

import pytest
from fastapi.testclient import TestClient

from twiggy.dataset import Allergen, VegType, load_dataset
from twiggy.explore import Explorer
from twiggy.main import app
from twiggy.menu import Menu
from twiggy.safety import Diet, is_safe
from twiggy.settings import REPO_ROOT

DATA = load_dataset(REPO_ROOT / "data")
MENU = Menu(DATA, speed_kmh=25)
EXPLORER = Explorer(MENU)
OPEN = {r.name for r in DATA.restaurants if r.is_open}


def test_every_dish_against_every_diet_and_allergen() -> None:
    for dish, diet, allergen in product(DATA.dishes, Diet, Allergen):
        if not is_safe(dish, diet, {allergen}):
            continue
        assert allergen not in dish.allergens
        if diet in (Diet.VEG, Diet.JAIN):
            assert dish.veg_type is VegType.VEG
        if diet is Diet.JAIN:
            assert dish.jain_friendly
        if diet is Diet.EGGETARIAN:
            assert dish.veg_type is not VegType.NONVEG


@pytest.mark.parametrize("city", MENU.cities)
@pytest.mark.parametrize("diet", list(Diet))
def test_plates_are_safe_open_and_varied(city: str, diet: Diet) -> None:
    for spice, allergen in product(range(6), Allergen):
        plate = EXPLORER.plate(
            city=city, diet=diet, avoid={allergen}, spice=spice, count=6, seed=spice
        )
        assert all(allergen not in d.allergens and d.restaurant in OPEN for d in plate.dishes)
        foods = [d.food for d in plate.dishes]
        cards = EXPLORER.foods(city=city, diet=diet, avoid={allergen})
        # Some strict diets have fewer than six foods in a city. Never fill the gap unsafely.
        assert len(foods) == len(set(foods)) == min(6, sum(c.blocked is None for c in cards))


def test_says_when_the_wanted_spice_does_not_exist() -> None:
    plate = EXPLORER.plate(city="Mumbai", diet=Diet.JAIN, avoid=[], spice=5, count=6, seed=1)
    assert not plate.exact_spice


def test_banning_an_allergen_replaces_only_the_wrong_dishes() -> None:
    def plate(avoid: set[Allergen], keep: list[str]) -> list[str]:
        found = EXPLORER.plate(
            city="Bengaluru", diet=Diet.NONVEG, avoid=avoid, spice=3, count=6, seed=4, keep=keep
        )
        return [d.id for d in found.dishes]

    before = plate(set(), [])
    unsafe = {d.id for d in DATA.dishes if Allergen.GLUTEN in d.allergens}
    after = plate({Allergen.GLUTEN}, before)
    assert set(before) & unsafe
    assert set(before) - unsafe <= set(after)
    assert not set(after) & unsafe


def test_foods_explain_why_they_are_blocked() -> None:
    cards = {
        f.food: f for f in EXPLORER.foods(city="Bengaluru", diet=Diet.VEG, avoid={Allergen.PEANUT})
    }
    assert len(cards) == 46
    assert cards["butter-chicken"].blocked == "diet"
    assert (cards["vada-pav"].blocked, cards["vada-pav"].blocked_by) == ("allergen", ["peanut"])
    assert cards["egg-biryani"].blocked == "not_here"


@pytest.mark.usefixtures("database")
def test_bad_requests_are_refused() -> None:
    with TestClient(app) as client:
        good = {"city": "Pune", "diet": "veg"}
        assert client.get("/api/plate", params=good).status_code == 200
        assert client.get("/api/plate", params=good | {"city": "Atlantis"}).status_code == 404
        for bad in ({"diet": "vegan-ish"}, {"avoid": "mystery"}, {"spice": 9}, {"count": 500}):
            assert client.get("/api/plate", params=good | bad).status_code == 422
