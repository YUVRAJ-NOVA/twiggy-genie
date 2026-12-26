"""The menu in memory, with everything searching needs worked out once."""

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property

from twiggy.dataset import Dataset, Dish, Restaurant
from twiggy.delivery import Point, city_centre, delivery_minutes, distance_km


class Size(StrEnum):
    """The end of a dish name: "Masala Dosa (Large)". About one dish in four has none.

    The data gives no order to them: a Large is as often cheaper than a Regular as it is dearer.
    So nothing here may say what a size costs. Every choice shows its own price.
    """

    REGULAR = "regular"
    LARGE = "large"
    COMBO = "combo"
    SPECIAL = "special"


_SIZE = re.compile(rf" \(({'|'.join(Size)})\)$", re.IGNORECASE)


def food_name(dish: Dish) -> str:
    """Masala Dosa (Large) and Masala Dosa are the same food."""
    return _SIZE.sub("", dish.name)


def size_of(dish: Dish) -> Size | None:
    found = _SIZE.search(dish.name)
    return Size(found[1].lower()) if found else None


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@dataclass(frozen=True, slots=True)
class Item:
    dish: Dish
    restaurant: Restaurant
    food: str  # The slug, for example "masala-dosa".
    size: Size | None


class Menu:
    def __init__(self, dataset: Dataset, speed_kmh: float, furthest_home_km: float = 40) -> None:
        self.dataset = dataset
        self._speed = speed_kmh
        self._furthest_home_km = furthest_home_km
        by_id = {r.id: r for r in dataset.restaurants}
        self.items = tuple(
            Item(d, by_id[d.restaurant_id], slug(food_name(d)), size_of(d)) for d in dataset.dishes
        )

    @cached_property
    def by_id(self) -> dict[str, Item]:
        return {i.dish.id: i for i in self.items}

    @cached_property
    def cities(self) -> tuple[str, ...]:
        return tuple(sorted({r.city for r in self.dataset.restaurants}))

    @cached_property
    def foods(self) -> dict[str, str]:
        """Slug to name, in alphabetical order."""
        return {slug(n): n for n in sorted({food_name(d) for d in self.dataset.dishes})}

    @cached_property
    def centres(self) -> dict[str, Point]:
        return {
            city: city_centre(r for r in self.dataset.restaurants if r.city == city)
            for city in self.cities
        }

    @cached_property
    def _on_sale(self) -> dict[str, tuple[Item, ...]]:
        return {
            city: tuple(i for i in self.items if i.restaurant.city == city and i.restaurant.is_open)
            for city in self.cities
        }

    def on_sale(self, city: str) -> tuple[Item, ...]:
        """Only open restaurants. A closed one can never be found, so it can never be ordered."""
        return self._on_sale[city]

    def closed(self, city: str) -> list[Item]:
        """Only to say "that restaurant is closed". Never offer these."""
        return [i for i in self.items if i.restaurant.city == city and not i.restaurant.is_open]

    def is_in_reach(self, city: str, home: Point) -> bool:
        return distance_km(self.centres[city], home) <= self._furthest_home_km

    def nearest_city(self, home: Point) -> str | None:
        """The city this place belongs to, if Twiggy delivers there."""
        city = min(self.cities, key=lambda c: distance_km(self.centres[c], home))
        return city if self.is_in_reach(city, home) else None

    def km_between(self, one: str, other: str) -> int:
        return round(distance_km(self.centres[one], self.centres[other]))

    def travel_km(self, city: str, home: Point | None = None) -> dict[str, float]:
        """Kilometres to each restaurant from home, or from the city centre without an address."""
        return {r.id: self.km_from(r, home) for r in self.dataset.restaurants if r.city == city}

    def minutes(self, item: Item, km: dict[str, float]) -> int:
        return self.minutes_for(item.dish.prep_minutes, km[item.restaurant.id])

    def minutes_for(self, prep_minutes: int, km: float) -> int:
        return delivery_minutes(prep_minutes, km, self._speed)

    def km_from(self, restaurant: Restaurant, home: Point | None) -> float:
        start = home or self.centres[restaurant.city]
        return distance_km(start, Point(restaurant.lat, restaurant.lng))
