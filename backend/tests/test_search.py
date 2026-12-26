"""The search must never break a limit, and must say honestly why it found nothing."""

import pytest
from fastapi.testclient import TestClient
from hypothesis import example, given, settings
from hypothesis import strategies as st

from twiggy.dataset import Allergen, load_dataset
from twiggy.main import app
from twiggy.menu import Menu
from twiggy.policies import Policies
from twiggy.safety import Diet, is_safe
from twiggy.search import FoundDish, FoundRestaurant, Limit, Search, Searcher, SearchResult
from twiggy.settings import get_settings
from twiggy.understand import Reader, load_words

DATA = load_dataset(get_settings().data_dir)
MENU = Menu(DATA, speed_kmh=25)
WORDS = load_words()
SEARCHER = Searcher(MENU, Reader(MENU, WORDS), Policies())
DISHES = {d.id: d for d in DATA.dishes}
RESTAURANTS = {r.id: r for r in DATA.restaurants}


def find(text: str = "", city: str = "Bengaluru", diet: Diet = Diet.NONVEG, **more) -> SearchResult:
    return SEARCHER.search(Search(city=city, diet=diet, text=text, **more))


def dishes(groups: list[FoundRestaurant]) -> list[FoundDish]:
    return [d for g in groups for d in g.dishes]


def test_the_promise_of_this_phase():
    """Veg, spicy, under 300 rupees, within 30 minutes."""
    for city in MENU.cities:
        limits = {"max_price": 300, "max_minutes": 30, "min_spice": 3}
        result = find(city=city, diet=Diet.VEG, restaurants=20, dishes_each=10, **limits)
        for d in dishes(result.restaurants):
            assert (d.price <= 300, d.minutes <= 30, d.spice >= 3) == (True, True, True)
            assert DISHES[d.id].veg_type == "veg"
    assert find(diet=Diet.VEG, max_price=300, max_minutes=30, min_spice=3).matches


words = st.sampled_from(
    [
        *(*WORDS.same_as, *WORDS.also_called, *WORDS.allergens, *WORDS.diets),
        *(*MENU.foods.values(), "no", "bina", "free", "or", ",", "spicy", "nonveg", "pizza"),
        *("Chinese", "Dosa Junction", "7", "।", "🍕", "बिरयानी", "bir", "p", "under", "sasta"),
    ]
)
searches = st.builds(
    Search,
    city=st.sampled_from(MENU.cities),
    diet=st.sampled_from(Diet),
    avoid=st.frozensets(st.sampled_from(Allergen), max_size=4),
    text=st.lists(words, max_size=5).map(lambda w: " ".join(w)[:200]),
    max_price=st.none() | st.integers(1, 900),
    max_minutes=st.none() | st.integers(1, 90),
    min_rating=st.none() | st.floats(0, 5),
    min_spice=st.none() | st.integers(0, 5),
    typing=st.booleans(),
    restaurants=st.just(20),
    dishes_each=st.just(10),
)


@settings(max_examples=400, deadline=None)
@given(searches)
def test_no_search_ever_shows_a_wrong_dish(ask: Search):
    result = SEARCHER.search(ask)
    for group in (*result.restaurants, *result.alternatives):
        assert RESTAURANTS[group.id].is_open
        assert RESTAURANTS[group.id].city == ask.city
        for shown in group.dishes:
            dish = DISHES[shown.id]
            assert dish.restaurant_id == group.id
            assert is_safe(dish, ask.diet, ask.avoid | frozenset(result.understood.avoid))
            assert shown.price == dish.price
    for shown in dishes(result.restaurants):
        assert not shown.misses
        assert ask.max_price is None or shown.price <= ask.max_price
        assert ask.max_minutes is None or shown.minutes <= ask.max_minutes
        assert ask.min_rating is None or shown.rating >= ask.min_rating
        assert ask.min_spice is None or shown.spice >= ask.min_spice


@settings(max_examples=300, deadline=None)
@given(searches)
def test_the_advice_is_true(ask: Search):
    """If it says "raise the price to 350 and you get 4 dishes", doing that gives 4 dishes."""
    fields = {Limit.PRICE: "max_price", Limit.MINUTES: "max_minutes", Limit.RATING: "min_rating"}
    for advice in SEARCHER.search(ask).change_one_limit:
        if advice.limit in fields:
            changed = ask.model_copy(update={fields[advice.limit]: advice.value})
            assert SEARCHER.search(changed).matches == advice.matches > 0


@pytest.mark.parametrize(
    ("typed", "food"),
    [
        ("panner tika", "paneer-tikka-salad"),
        ("chiken biryani", "hyderabadi-chicken-biryani"),
        ("masla dosa", "masala-dosa"),
        ("jhinga", "prawn-curry"),
        ("golgappe", "pani-puri"),
        ("daal makhni", "dal-makhani"),
        ("order 10 paneer biryanis for the office", "paneer-biryani"),
        ("egg fried rice please", "egg-fried-rice"),
    ],
)
def test_typos_and_hindi_words(typed: str, food: str):
    assert food in find(typed).understood.foods


@pytest.mark.parametrize(
    "typed",
    [
        "pizza",
        "chai",
        "naan",
        "sushi",
        "burger",
        "momos",
        "beer",
        "fries",
        "muesli",
        "🍕",
        "asdfgh",
    ],
)
def test_food_that_is_not_sold_is_never_guessed(typed: str):
    for result in (find(typed), typing(typed)):
        assert result.matches == 0
        assert result.understood.unknown_words == [typed]


@pytest.mark.parametrize(
    ("typed", "allergen"),
    [
        ("something with no peanuts", "peanut"),
        ("peanut free", "peanut"),
        ("bina anda", "egg"),
        ("I am allergic to soy", "soy"),
        ("dairy nahi", "dairy"),
        ("no shrimp", "shellfish"),
    ],
)
def test_unwanted_food_is_avoided_not_searched(typed: str, allergen: str):
    result = find(typed, restaurants=20, dishes_each=10)
    assert allergen in result.understood.avoid
    assert result.matches
    assert all(allergen not in d.allergens for d in dishes(result.restaurants))


@pytest.mark.parametrize(
    ("typed", "avoid"),
    [
        ("no dairy or egg", {"dairy", "egg"}),
        ("no dairy, soy and egg please", {"dairy", "soy", "egg"}),
        ("anda aur doodh nahi", {"egg", "dairy"}),
        ("I don't want any peanuts", {"peanut"}),
        ("no nuts and paneer", {"peanut", "tree_nut"}),
        ("no, egg fried rice", set()),
        ("egg fried rice, no soy", {"soy"}),
        ("chicken biryani", set()),
    ],
)
def test_no_covers_exactly_what_was_meant(typed: str, avoid: set[str]):
    assert set(find(typed).understood.avoid) == avoid


def typing(text: str, city: str = "Pune", diet: Diet = Diet.NONVEG, **more) -> SearchResult:
    return find(text, city, diet, typing=True, **more)


def every_start(name: str) -> list[str]:
    return [name[:n] for n in range(1, len(name) + 1)]


@pytest.mark.parametrize(("food", "name"), MENU.foods.items())
def test_a_dish_is_never_lost_while_its_name_is_typed(food: str, name: str):
    """The bug that started this: "bir" said "not found" although biryani was coming."""
    for start in every_start(name):
        u = typing(start).understood
        assert not u.unknown_words, start
        # "Veg" and "Hot" are wishes; everything else must already lead to this food.
        assert food in u.foods or (not u.foods and (u.diet or u.spicy is not None)), start


def test_no_known_word_says_not_found_while_it_is_typed():
    cuisines = {r.cuisine for r in DATA.restaurants}
    places = [r.name for r in DATA.restaurants if r.city == "Pune"]
    for name in (*cuisines, *places, *WORDS.same_as, *WORDS.diets, *WORDS.spicy):
        for start in every_start(name):
            assert not typing(start).understood.unknown_words, start


def test_suggestions_always_lead_somewhere():
    for typed in ("b", "bir", "ch", "chi", "dosa j", "egg", "masala", "no", "p", "tadka"):
        for city in MENU.cities:
            for diet in Diet:
                for idea in typing(typed, city, diet).suggestions:
                    assert typing(idea.text, city, diet).matches, (typed, city, diet, idea.text)


def test_dishes_named_like_the_typed_letters_come_first():
    first = dishes(typing("ch", "Bengaluru").restaurants)[0]
    assert any(part.startswith("ch") for part in first.name.lower().split())


@pytest.mark.parametrize(
    ("typed", "food"),
    [
        ("biriyani", "veg-dum-biryani"),
        ("briyani", "veg-dum-biryani"),
        ("panir", "kadai-paneer"),
        ("chikan", "butter-chicken"),
        ("chkn", "butter-chicken"),
        ("vadapav", "vada-pav"),
        ("vada pao", "vada-pav"),
        ("gol gappe", "pani-puri"),
        ("chow mein", "veg-hakka-noodles"),
        ("karahi", "kadai-paneer"),
        ("choley", "chole-bhature"),
        ("roganjosh", "rogan-josh"),
        ("बिरयानी", "veg-dum-biryani"),
        ("पनीर", "kadai-paneer"),
        ("चिकन", "butter-chicken"),
        ("डोसा", "masala-dosa"),
        ("दाल मखनी", "dal-makhani"),
    ],
)
def test_the_many_ways_people_write_a_dish(typed: str, food: str):
    assert food in find(typed).understood.foods
    assert food in typing(typed).understood.foods


@pytest.mark.parametrize("typed", ["no penuts", "no peanutt", "bina mungfalli", "मूंगफली नहीं"])
def test_a_misspelled_allergen_is_still_avoided(typed: str):
    result = find(typed, restaurants=20, dishes_each=25)
    assert "peanut" in result.understood.avoid
    assert all("peanut" not in d.allergens for d in dishes(result.restaurants))


@pytest.mark.parametrize(
    ("typed", "price", "minutes"),
    [
        ("biryani under 300", 300, None),
        ("less than 200", 200, None),
        ("₹250 paneer", 250, None),
        ("300 ke andar dosa", 300, None),
        ("200 rs tak", 200, None),
        ("dosa in 30 min", None, 30),
        ("spicy under 300 within 25 minutes", 300, 25),
        ("2 dosa", None, None),
        ("300", 300, None),
        (" 7 ", None, None),
    ],
)
def test_typed_limits(typed: str, price: int | None, minutes: int | None):
    u = find(typed).understood
    assert (u.max_price, u.max_minutes) == (price, minutes)


def test_a_typed_limit_never_loosens_a_filter():
    found = dishes(find("under 500", max_price=150, restaurants=20).restaurants)
    assert found
    assert all(d.price <= 150 for d in found)


def test_cheapest_and_fastest():
    cheap = dishes(find("sasta paneer").restaurants)[0]
    assert cheap.price == min(
        d.price for d in dishes(find("paneer", restaurants=20, dishes_each=25).restaurants)
    )
    fast = dishes(find("paneer jaldi").restaurants)[0]
    assert fast.minutes == min(
        d.minutes for d in dishes(find("paneer", restaurants=20, dishes_each=25).restaurants)
    )


def test_a_dish_from_one_restaurant():
    result = find("kadai paneer from Tadka Cafe 73", restaurants=20)
    assert result.matches
    assert {r.name for r in result.restaurants} == {"Tadka Cafe 73"}
    assert {d.food for d in dishes(result.restaurants)} == {"kadai-paneer"}


def test_two_dishes_in_one_search():
    assert {"idli-sambar", "masala-dosa"} <= set(find("dosa and idli").understood.foods)


def test_other_cities_that_have_it():
    result = typing("bir", "Bengaluru")
    assert result.matches == 0
    assert result.understood.read_as == ["biryani"]
    for other in result.other_cities:
        assert typing("bir", other.city).matches == other.matches > 0


def test_it_admits_what_the_menu_does_not_say():
    assert find("dosa no onion").understood.cannot_check == ["onion"]


@pytest.mark.parametrize(
    ("typed", "unlabelled"),
    [
        *(
            ("I am allergic to fish", ["fish"]),
            ("machli nahi", ["fish"]),
            ("no fish curry", ["fish"]),
        ),
        *(("no shellfish", []), ("no prawns", []), ("no chicken", []), ("fish fry", [])),
    ],
)
def test_an_allergy_without_a_label_is_never_silent(typed: str, unlabelled: list[str]):
    """Fish Fry lists no allergens at all, because the dataset does not know fish."""
    found = find(typed, city="Chennai", restaurants=20, dishes_each=25)
    assert found.understood.cannot_check == unlabelled
    if unlabelled:
        assert "fish-fry" not in {d.food for d in dishes(found.restaurants)}


@pytest.mark.parametrize(
    ("typed", "spicy"),
    [("teekha", True), ("teekha nahi", False), ("not spicy", False), ("mild", False)],
)
def test_spicy_and_not_spicy(typed: str, spicy: bool):
    found = dishes(find(typed, restaurants=20, dishes_each=10).restaurants)
    assert found
    assert all((d.spice >= 3) is spicy for d in found)


def test_typed_diet_can_only_be_stricter():
    city = "Hyderabad"
    veg = dishes(find("veg biryani", city, restaurants=20, dishes_each=10).restaurants)
    assert veg
    assert {d.veg_type for d in veg} == {"veg"}
    # A vegetarian who types "non veg" still only gets veg food.
    assert find("non veg biryani", city, Diet.VEG).matches == 0


def test_a_restaurant_that_does_not_exist_is_not_guessed():
    result = find("order from Spice House 7, whatever they recommend")
    assert result.matches == 0
    assert "Dosa Junction 7" in [r.name for r in result.similar_restaurants]


def test_closed_restaurants_are_named_but_never_offered():
    for closed in (r for r in DATA.restaurants if not r.is_open):
        result = find(closed.name, closed.city)
        assert result.matches == 0
        assert closed.name in [r.name for r in result.closed_now]


def test_an_allergy_gives_a_reason_and_something_similar():
    result = find("egg fried rice", "Chennai", avoid=frozenset({Allergen.EGG}))
    assert result.matches == 0
    assert result.hidden_for_safety.allergens[Allergen.EGG]
    assert {d.food for d in dishes(result.alternatives)} == {"schezwan-fried-rice"}


def test_suggestions_are_different_foods():
    foods = [d.food for d in dishes(find("pizza").alternatives)]
    assert len(foods) == len(set(foods)) == 4


def test_impossible_limits_still_get_the_nearest_option():
    result = find("biryani", diet=Diet.JAIN, max_price=60, max_minutes=15)
    assert not result.restaurants
    assert all(d.misses for d in dishes(result.alternatives))
    assert result.alternatives


# Letters that people never see, but that copying from other apps can bring along.
unusual = st.text(
    st.sampled_from("0123456789 \t\x1f\x85\u00a0\u200b\u0660\u0966\u00b2\u20b9,.-/'"), max_size=20
)


@settings(max_examples=500, deadline=None)
@example("0\x1f", False)
@example("300\x1f", True)
@given(st.text(max_size=60) | unusual, st.booleans())
def test_strange_text_never_breaks_it(text: str, is_typing: bool):
    find(text, typing=is_typing)


def test_every_word_in_the_word_list_leads_to_something_on_the_menu():
    assert set(WORDS.also_called) <= set(MENU.foods)
    for typed in WORDS.same_as.keys() - WORDS.not_sold:
        understood = find(typed).understood
        assert understood.foods or understood.cuisines, typed


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({}, 200),
        ({"city": "Atlantis"}, 404),
        ({"diet": "vegan"}, 422),
        ({"max_price": 0}, 422),
        ({"lat": 12.9}, 422),
        ({"min_spice": 4, "max_spice": 1}, 422),
        ({"text": "x" * 201}, 422),
        ({"pice": 100}, 422),
    ],
)
def test_the_api_refuses_bad_questions(database: None, change: dict[str, object], status: int):
    with TestClient(app) as client:
        query = {"city": "Pune", "diet": "veg", "avoid": ["peanut", "soy"], **change}
        assert client.get("/api/search", params=query).status_code == status


@pytest.mark.parametrize("path", ["/api/search?text=paneer", "/api/plate?food=pav-bhaji"])
def test_delivery_time_starts_at_the_persons_door(database: None, path: str):
    def minutes(home: str | None) -> list[int]:
        headers = {"Twiggy-Home": home} if home else {}
        with TestClient(app) as client:
            answer = client.get(f"{path}&city=Pune&diet=veg", headers=headers)
        assert answer.status_code == 200, answer.text
        groups = answer.json().get("restaurants") or [answer.json()]
        return [d["minutes"] for g in groups for d in g["dishes"]]

    pune = [r for r in DATA.restaurants if r.city == "Pune"]
    corner = max(pune, key=lambda r: r.lat + r.lng)
    centre = minutes(None)
    assert minutes(f"{corner.lat + 0.2:.4f},{corner.lng:.4f}") != centre
    assert minutes("28.6,77.2") == centre  # Delhi: too far, so it cannot be this person's door.


def test_a_strange_home_is_refused(database: None):
    with TestClient(app) as client:
        headers = {"Twiggy-Home": "here, there"}
        assert client.get("/api/search?city=Pune&diet=veg", headers=headers).status_code == 422
