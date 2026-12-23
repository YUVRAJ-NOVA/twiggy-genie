"""Picks dishes for the home page: six different foods at once, and the wall of all foods."""

import random
import re
from collections.abc import Collection
from enum import StrEnum
from functools import cached_property

from pydantic import BaseModel

from twiggy.dataset import Allergen, Dataset, Dish, Restaurant, VegType
from twiggy.delivery import Point, city_centre, delivery_minutes, distance_km
from twiggy.safety import Diet, fits_diet, is_safe

_SIZE = re.compile(r" \((?:Combo|Large|Regular|Special)\)$")


def food_name(dish: Dish) -> str:
    """Masala Dosa (Large) and Masala Dosa are the same food."""
    return _SIZE.sub("", dish.name)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class PlateDish(BaseModel):
    id: str
    food: str
    name: str
    restaurant: str
    price: int
    minutes: int
    spice: int
    rating: float
    veg_type: VegType
    allergens: list[Allergen]


class Plate(BaseModel):
    dishes: list[PlateDish]
    exact_spice: bool


class Blocked(StrEnum):
    DIET = "diet"
    ALLERGEN = "allergen"
    NOT_HERE = "not_here"


class FoodCard(BaseModel):
    food: str
    name: str
    blocked: Blocked | None
    blocked_by: list[Allergen]
    from_price: int | None


class Explorer:
    def __init__(self, dataset: Dataset, speed_kmh: float) -> None:
        self._dataset = dataset
        self._speed = speed_kmh
        self._restaurants = {r.id: r for r in dataset.restaurants}
        self._minutes = self._delivery_times()

    @cached_property
    def cities(self) -> list[str]:
        return sorted({r.city for r in self._dataset.restaurants})

    def _delivery_times(self) -> dict[str, int]:
        by_city: dict[str, list[Restaurant]] = {}
        for r in self._dataset.restaurants:
            by_city.setdefault(r.city, []).append(r)
        centre = {city: city_centre(rs) for city, rs in by_city.items()}
        km = {
            r.id: distance_km(centre[r.city], Point(r.lat, r.lng))
            for r in self._dataset.restaurants
        }
        return {
            d.id: delivery_minutes(d.prep_minutes, km[d.restaurant_id], self._speed)
            for d in self._dataset.dishes
        }

    def _on_sale(self, city: str) -> list[Dish]:
        open_here = {r.id for r in self._dataset.restaurants if r.city == city and r.is_open}
        return [d for d in self._dataset.dishes if d.restaurant_id in open_here]

    def plate(
        self,
        *,
        city: str,
        diet: Diet,
        avoid: Collection[Allergen],
        spice: int | None,
        count: int,
        seed: int,
        food: str | None = None,
        keep: Collection[str] = (),
        skip: Collection[str] = (),
    ) -> Plate:
        options = [
            d
            for d in self._on_sale(city)
            if is_safe(d, diet, avoid)
            and (food is None or slug(food_name(d)) == food)
            and slug(food_name(d)) not in skip
        ]

        # Closest to the wanted spice first; then good ratings, with a little luck for variety.
        luck = random.Random(seed)  # noqa: S311 - not used for security
        ranked = sorted(
            options,
            key=lambda d: (
                0 if spice is None else abs(d.spice_level - spice),
                -(d.rating + luck.uniform(0, 2.5)),
            ),
        )
        # Dishes already on the plate stay if they still fit, so only the wrong ones change.
        chosen = {
            food_name(d): d
            for d in options
            if d.id in keep and (spice is None or d.spice_level == spice)
        }
        for dish in ranked:
            if len(chosen) == count:
                break
            chosen.setdefault(food_name(dish), dish)

        return Plate(
            dishes=[self._card(d) for d in chosen.values()],
            exact_spice=spice is None or all(d.spice_level == spice for d in chosen.values()),
        )

    def _card(self, d: Dish) -> PlateDish:
        return PlateDish(
            id=d.id,
            food=slug(food_name(d)),
            name=d.name,
            restaurant=self._restaurants[d.restaurant_id].name,
            price=d.price,
            minutes=self._minutes[d.id],
            spice=d.spice_level,
            rating=d.rating,
            veg_type=d.veg_type,
            allergens=sorted(d.allergens),
        )

    def foods(self, *, city: str, diet: Diet, avoid: Collection[Allergen]) -> list[FoodCard]:
        here: dict[str, list[Dish]] = {}
        for d in self._on_sale(city):
            here.setdefault(food_name(d), []).append(d)
        every = sorted({food_name(d) for d in self._dataset.dishes})
        return [self._food_card(name, here.get(name, []), diet, avoid) for name in every]

    @staticmethod
    def _food_card(
        name: str, dishes: list[Dish], diet: Diet, avoid: Collection[Allergen]
    ) -> FoodCard:
        safe = [d for d in dishes if is_safe(d, diet, avoid)]
        blocked: Blocked | None = None
        by: list[Allergen] = []
        if not safe:
            right_diet = [d for d in dishes if fits_diet(d, diet)]
            if not dishes:
                blocked = Blocked.NOT_HERE
            elif not right_diet:
                blocked = Blocked.DIET
            else:
                blocked = Blocked.ALLERGEN
                by = sorted({a for d in right_diet for a in d.allergens if a in avoid})
        return FoodCard(
            food=slug(name),
            name=name,
            blocked=blocked,
            blocked_by=by,
            from_price=min((d.price for d in safe), default=None),
        )
