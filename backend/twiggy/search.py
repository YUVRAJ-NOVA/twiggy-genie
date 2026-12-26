"""Finds dishes. Safety and opening status always apply; every other limit can be explained."""

from collections import Counter
from collections.abc import Callable, Collection, Iterable
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from twiggy.dataset import Allergen, VegType
from twiggy.delivery import Point
from twiggy.menu import Item, Menu, Size
from twiggy.policies import Policies
from twiggy.safety import Diet, fits_diet, is_safe
from twiggy.spelling import plain
from twiggy.understand import LONGEST_TEXT, Meaning, Reader, Sort

Spice = Annotated[int, Field(ge=0, le=5)]


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    city: str
    diet: Diet
    avoid: frozenset[Allergen] = frozenset()
    text: Annotated[str, Field(max_length=LONGEST_TEXT)] = ""
    typing: bool = False
    """True while someone is still typing, so "bir" already finds biryani."""
    cuisine: Annotated[str | None, Field(max_length=40)] = None
    max_price: Annotated[int | None, Field(gt=0)] = None
    max_minutes: Annotated[int | None, Field(gt=0)] = None
    min_rating: Annotated[float | None, Field(ge=0, le=5)] = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    sort: Sort = Sort.BEST
    lat: Annotated[float | None, Field(ge=-90, le=90)] = None
    lng: Annotated[float | None, Field(ge=-180, le=180)] = None
    restaurants: Annotated[int, Field(ge=1, le=20)] = 5
    dishes_each: Annotated[int, Field(ge=1, le=25)] = 3

    @model_validator(mode="after")
    def check_pairs(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        if None not in (self.min_spice, self.max_spice) and self.min_spice > self.max_spice:  # type: ignore[operator]
            raise ValueError("min_spice is higher than max_spice")
        return self

    @property
    def home(self) -> Point | None:
        return None if self.lat is None or self.lng is None else Point(self.lat, self.lng)


class Limit(StrEnum):
    TEXT = "text"
    CUISINE = "cuisine"
    PRICE = "max_price"
    MINUTES = "max_minutes"
    RATING = "min_rating"
    SPICE = "spice"
    SIZE = "size"


class FoundDish(BaseModel):
    id: str
    name: str
    food: str
    price: int
    minutes: int
    spice: int
    rating: float
    veg_type: VegType
    allergens: list[Allergen]
    misses: list[Limit]
    """Limits this dish does not meet. Always empty except in `alternatives`."""


class FoundRestaurant(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    distance_km: float
    dishes: list[FoundDish]


class RestaurantName(BaseModel):
    id: str
    name: str
    city: str


class Understood(BaseModel):
    """What the typed words were taken to mean, so a wrong guess is easy to notice."""

    read_as: list[str]
    foods: list[str]
    cuisines: list[str]
    restaurants: list[RestaurantName]
    unknown_words: list[str]
    all_words_matched: bool
    diet: Diet | None
    spicy: bool | None
    avoid: list[Allergen]
    cannot_check: list[str]
    max_price: int | None
    max_minutes: int | None
    sort: Sort | None
    light: bool
    size: Size | None


class Suggestion(BaseModel):
    """A way to finish or narrow what is being typed. It always leads to at least one dish."""

    text: str
    food: str | None = None


class OtherCity(BaseModel):
    city: str
    matches: int
    km: int
    """From the person's own city: how impossible a delivery from there would be."""


class WhyNothing(BaseModel):
    """Changing only this limit to `value` would give `matches` dishes."""

    limit: Limit
    value: float | None
    matches: int


class HiddenForSafety(BaseModel):
    """Dishes that matched but are not safe for this person. This is never negotiable."""

    diet: int
    allergens: dict[Allergen, int]


class SearchResult(BaseModel):
    matches: int
    restaurants: list[FoundRestaurant]
    understood: Understood
    hidden_for_safety: HiddenForSafety
    similar_restaurants: list[RestaurantName]
    closed_now: list[RestaurantName]
    """Restaurants that have a match but are closed. Nothing can be ordered from them."""
    change_one_limit: list[WhyNothing]
    alternatives: list[FoundRestaurant]
    other_cities: list[OtherCity]
    suggestions: list[Suggestion]


Test = Callable[[Item], bool]


class Searcher:
    def __init__(self, menu: Menu, reader: Reader, policies: Policies) -> None:
        self._menu = menu
        self.reader = reader
        self._weights = policies.ranking
        self._spicy_from = policies.spicy_from

    def search(self, ask: Search) -> SearchResult:
        km = self._menu.travel_km(ask.city, ask.home)
        meaning = self.reader.read(ask.text, ask.city, typing=ask.typing)
        ask = _with_typed_wishes(ask, meaning)
        # What stands in the words counts before the general order.
        sorts = meaning.sorts or (ask.sort,)
        avoid = ask.avoid | meaning.avoid
        tests = self._tests(ask, meaning, km)
        on_sale = self._menu.on_sale(ask.city)

        wanted = _matching(on_sale, tests)
        found = _safe(wanted, ask, meaning)
        change: list[WhyNothing] = []
        others: list[FoundRestaurant] = []
        closed: list[RestaurantName] = []
        cities: list[OtherCity] = []
        if not found:
            options = _safe(on_sale, ask, meaning)
            change = self._what_to_change(ask, meaning, tests, options, km)
            near = self._nearest(meaning, options, tests)
            others = self._present(near, km, 4, 1, tests, sorts, mix=True)
            shut = _safe(_matching(self._menu.closed(ask.city), tests), ask, meaning)
            closed = [_name(r) for r in {i.restaurant.id: i.restaurant for i in shut}.values()]
            cities = self._elsewhere(ask, meaning)

        return SearchResult(
            matches=len(found),
            restaurants=self._present(
                found,
                km,
                ask.restaurants,
                ask.dishes_each,
                tests,
                sorts,
                named=self.reader.foods_named(ask.text) & meaning.foods,
            ),
            understood=Understood(
                read_as=list(meaning.read_as),
                foods=sorted(meaning.foods),
                cuisines=sorted(meaning.cuisines),
                restaurants=[_name(r) for r in meaning.restaurants],
                unknown_words=list(meaning.unknown),
                all_words_matched=meaning.all_words_matched,
                diet=meaning.diet,
                spicy=meaning.spicy,
                avoid=sorted(meaning.avoid),
                cannot_check=list(meaning.cannot_check),
                max_price=meaning.max_price,
                max_minutes=meaning.max_minutes,
                sort=meaning.sort,
                light=meaning.light,
                size=meaning.size,
            ),
            hidden_for_safety=_hidden(wanted, ask.diet, avoid),
            similar_restaurants=[_name(r) for r in meaning.similar_restaurants],
            closed_now=closed,
            change_one_limit=change,
            alternatives=others,
            other_cities=cities,
            suggestions=self._suggest(ask, meaning, found) if ask.typing else [],
        )

    def _elsewhere(self, ask: Search, meaning: Meaning) -> list[OtherCity]:
        """No biryani here does not mean Twiggy has none."""
        if not (meaning.foods or meaning.cuisines) or meaning.restaurants or ask.home:
            return []
        counts = [
            OtherCity(
                city=city,
                km=self._menu.km_between(ask.city, city),
                matches=len(
                    _safe(
                        _matching(
                            self._menu.on_sale(city),
                            self._tests(ask, meaning, self._menu.travel_km(city)),
                        ),
                        ask,
                        meaning,
                    )
                ),
            )
            for city in self._menu.cities
            if city != ask.city
        ]
        return sorted((c for c in counts if c.matches), key=lambda c: -c.matches)

    def _suggest(self, ask: Search, meaning: Meaning, found: list[Item]) -> list[Suggestion]:
        typed = plain(ask.text).strip()
        if not typed:
            return []
        names = self._menu.foods
        counts = Counter(i.food for i in found if i.food in meaning.foods)
        foods = sorted(counts, key=lambda f: (not plain(names[f]).startswith(typed), -counts[f], f))
        safe_places = {i.restaurant.id for i in _safe(self._menu.on_sale(ask.city), ask, meaning)}
        places = [
            r.name for r in self.reader.restaurants_like(ask.text, ask.city) if r.id in safe_places
        ]
        here = {i.restaurant.cuisine for i in found}
        ideas = [
            *(Suggestion(text=c) for c in sorted(meaning.cuisines & here)),
            *(Suggestion(text=names[f], food=f) for f in foods[:6]),
            *(Suggestion(text=name) for name in sorted(places)[:3]),
        ]
        return [i for i in ideas if plain(i.text) != typed]

    def _tests(self, ask: Search, meaning: Meaning, km: dict[str, float]) -> dict[Limit, Test]:
        """One test per limit, so each can be lifted by itself to explain an empty result."""
        tests: dict[Limit, Test] = {}
        if meaning.says_what:
            ids = {r.id for r in meaning.restaurants}
            tests[Limit.TEXT] = lambda i: (
                not meaning.nothing_found
                and i.food not in meaning.not_foods
                and (not meaning.only_nonveg or i.dish.veg_type == "nonveg")
                and (not ids or i.restaurant.id in ids)
                and (not meaning.light or i.food in self.reader.light_foods)
                and _is_about(i, meaning)
            )
        if (cuisine := ask.cuisine) is not None:
            tests[Limit.CUISINE] = lambda i: i.restaurant.cuisine.lower() == cuisine.lower()
        if (price := ask.max_price) is not None:
            tests[Limit.PRICE] = lambda i: i.dish.price <= price
        if (minutes := ask.max_minutes) is not None:
            tests[Limit.MINUTES] = lambda i: self._menu.minutes(i, km) <= minutes
        if (rating := ask.min_rating) is not None:
            tests[Limit.RATING] = lambda i: i.dish.rating >= rating
        if (size := meaning.size) is not None:
            tests[Limit.SIZE] = lambda i: i.size == size
        low, high = self._spice(ask, meaning)
        if low is not None or high is not None:
            tests[Limit.SPICE] = lambda i: (
                (low is None or i.dish.spice_level >= low)
                and (high is None or i.dish.spice_level <= high)
            )
        return tests

    def _spice(self, ask: Search, meaning: Meaning) -> tuple[int | None, int | None]:
        """An exact level wins over the word "spicy"."""
        if meaning.spicy is None or (ask.min_spice, ask.max_spice) != (None, None):
            return ask.min_spice, ask.max_spice
        return (self._spicy_from, None) if meaning.spicy else (None, self._spicy_from - 1)

    def _what_to_change(
        self,
        ask: Search,
        meaning: Meaning,
        tests: dict[Limit, Test],
        safe: list[Item],
        km: dict[str, float],
    ) -> list[WhyNothing]:
        answer: list[WhyNothing] = []
        for limit in tests:
            left = [i for i in safe if all(t(i) for name, t in tests.items() if name != limit)]
            if not left:
                continue
            value: float | None = None
            match limit:
                case Limit.PRICE:
                    value = min(i.dish.price for i in left)
                case Limit.MINUTES:
                    value = min(self._menu.minutes(i, km) for i in left)
                case Limit.RATING:
                    value = max(i.dish.rating for i in left)
                case Limit.SPICE:
                    levels = {i.dish.spice_level for i in left}
                    low, _ = self._spice(ask, meaning)
                    value = max(levels) if low is not None and max(levels) < low else min(levels)
            answer.append(
                WhyNothing(limit=limit, value=value, matches=self._at(limit, value, left, km))
            )
        return answer

    def _at(self, limit: Limit, value: float | None, left: list[Item], km: dict[str, float]) -> int:
        read: dict[Limit, Callable[[Item], float]] = {
            Limit.PRICE: lambda i: i.dish.price,
            Limit.MINUTES: lambda i: self._menu.minutes(i, km),
            Limit.RATING: lambda i: i.dish.rating,
            Limit.SPICE: lambda i: i.dish.spice_level,
        }
        if value is None or limit not in read:
            return len(left)
        return sum(read[limit](i) == value for i in left)

    def _nearest(self, meaning: Meaning, safe: list[Item], tests: dict[Limit, Test]) -> list[Item]:
        """Safe dishes that miss the fewest limits, and of those, the most similar foods."""
        if not tests:
            return []
        words = (Limit.TEXT, Limit.CUISINE, Limit.SIZE)
        numbers = [t for limit, t in tests.items() if limit not in words]
        right_size = tests.get(Limit.SIZE, lambda _: True)
        cuisines = meaning.cuisines | {
            i.restaurant.cuisine for i in self._menu.items if i.food in meaning.foods
        }

        def far(item: Item) -> tuple[int, int, bool, bool]:
            return (
                sum(not t(item) for t in numbers),
                -self.reader.likeness(item.food, meaning.foods),
                item.restaurant.cuisine not in cuisines,
                # Another size of the same dosa is nearer than a large something else.
                not right_size(item),
            )

        ordered = {i.dish.id: far(i) for i in safe if i.food not in meaning.not_foods}
        closest = min(ordered.values(), default=None)
        return [i for i in safe if ordered.get(i.dish.id) == closest and closest is not None]

    def _present(
        self,
        items: Iterable[Item],
        km: dict[str, float],
        restaurants: int,
        dishes_each: int,
        tests: dict[Limit, Test],
        sorts: tuple[Sort, ...],
        *,
        named: Collection[str] = (),
        mix: bool = False,
    ) -> list[FoundRestaurant]:
        first: dict[Sort, Callable[[Item], float]] = {
            Sort.BEST: lambda i: i.food not in named,
            Sort.CHEAPEST: lambda i: i.dish.price,
            Sort.FASTEST: lambda i: self._menu.minutes(i, km),
            Sort.SPICIEST: lambda i: -i.dish.spice_level,
            Sort.TOP_RATED: lambda i: -i.dish.rating,
        }
        items = list(items)
        wish = (
            first[sorts[0]] if len(sorts) == 1 else _all_at_once([first[s] for s in sorts], items)
        )
        ranked = sorted(items, key=lambda i: (wish(i), -self._score(i, km), i.dish.id))
        if mix:  # Only the best of each food, so the suggestions differ from each other.
            different = _first_of_each(ranked, lambda i: i.food)
            ranked = different if len(different) > 1 else ranked
        grouped: dict[str, list[Item]] = {}
        for item in ranked:
            grouped.setdefault(item.restaurant.id, []).append(item)
        return [
            self._card(group, km, dishes_each, tests)
            for group in list(grouped.values())[:restaurants]
        ]

    def _score(self, item: Item, km: dict[str, float]) -> float:
        w = self._weights
        return (
            w.dish_rating * item.dish.rating / 5
            + w.restaurant_rating * item.restaurant.rating / 5
            + w.speed * max(0.0, 1 - self._menu.minutes(item, km) / 60)
            + w.price * max(0.0, 1 - item.dish.price / 1000)
        )

    def _card(
        self, group: list[Item], km: dict[str, float], count: int, tests: dict[Limit, Test]
    ) -> FoundRestaurant:
        r = group[0].restaurant
        # The same dish can be listed twice at different prices. The best one of each name comes
        # first, and the others only if there is room for everything.
        unique = _first_of_each(group, lambda i: i.dish.name)
        chosen = {i.dish.id for i in unique}
        unique += [i for i in group if i.dish.id not in chosen]
        return FoundRestaurant(
            id=r.id,
            name=r.name,
            cuisine=r.cuisine,
            rating=r.rating,
            distance_km=round(km[r.id], 1),
            dishes=[
                FoundDish(
                    id=i.dish.id,
                    name=i.dish.name,
                    food=i.food,
                    price=i.dish.price,
                    minutes=self._menu.minutes(i, km),
                    spice=i.dish.spice_level,
                    rating=i.dish.rating,
                    veg_type=i.dish.veg_type,
                    allergens=sorted(i.dish.allergens),
                    misses=[limit for limit, test in tests.items() if not test(i)],
                )
                for i in unique[:count]
            ],
        )


def _all_at_once(
    wishes: list[Callable[[Item], float]], items: list[Item]
) -> Callable[[Item], float]:
    """ "Cheap, fast and tasty": the place of a dish in each list, added up."""
    places = []
    for wish in wishes:
        values = sorted({wish(i) for i in items})
        places.append((wish, {v: n / len(values) for n, v in enumerate(values)}))
    return lambda i: sum(place[wish(i)] for wish, place in places)


def _is_about(item: Item, meaning: Meaning) -> bool:
    food = item.food in meaning.foods
    cuisine = item.restaurant.cuisine in meaning.cuisines
    if meaning.food_or_cuisine:
        return food or cuisine
    return (food or not meaning.foods) and (cuisine or not meaning.cuisines)


def _first_of_each(items: Iterable[Item], what: Callable[[Item], str]) -> list[Item]:
    firsts: dict[str, Item] = {}
    for item in items:
        firsts.setdefault(what(item), item)
    return list(firsts.values())


def _matching(items: Iterable[Item], tests: dict[Limit, Test]) -> list[Item]:
    return [i for i in items if all(t(i) for t in tests.values())]


def _safe(items: Iterable[Item], ask: Search, meaning: Meaning) -> list[Item]:
    """Typed words such as "jain" or "no egg" can only add to the person's own rules."""
    avoid = ask.avoid | meaning.avoid
    return [
        i
        for i in items
        if is_safe(i.dish, ask.diet, avoid)
        and (meaning.diet is None or fits_diet(i.dish, meaning.diet))
    ]


def _with_typed_wishes(ask: Search, meaning: Meaning) -> Search:
    """Between a filter and typed words such as "under 300", the stricter one counts."""

    def stricter(*limits: int | None) -> int | None:
        return min((n for n in limits if n is not None), default=None)

    return ask.model_copy(
        update={
            "max_price": stricter(ask.max_price, meaning.max_price),
            "max_minutes": stricter(ask.max_minutes, meaning.max_minutes),
        }
    )


def _name(restaurant: object) -> RestaurantName:
    return RestaurantName.model_validate(restaurant, from_attributes=True)


def _hidden(wanted: list[Item], diet: Diet, avoid: Collection[Allergen]) -> HiddenForSafety:
    right_diet = [i for i in wanted if fits_diet(i.dish, diet)]
    counts = {a: sum(a in i.dish.allergens for i in right_diet) for a in sorted(avoid)}
    return HiddenForSafety(
        diet=len(wanted) - len(right_diet), allergens={a: n for a, n in counts.items() if n}
    )
