"""Picks dishes: six different foods for the home page, the wall of all foods, and safe ideas for
a cart."""

import random
from collections.abc import Collection
from enum import StrEnum

from pydantic import BaseModel

from twiggy.dataset import Allergen, VegType
from twiggy.delivery import Point
from twiggy.menu import Item, Menu
from twiggy.safety import Diet, Rules, fits_diet, is_safe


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
    def __init__(self, menu: Menu) -> None:
        self._menu = menu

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
        home: Point | None = None,
    ) -> Plate:
        options = [
            i
            for i in self._menu.on_sale(city)
            if is_safe(i.dish, diet, avoid)
            and (food is None or i.food == food)
            and i.food not in skip
        ]

        # Closest to the wanted spice first; then good ratings, with a little luck for variety.
        luck = random.Random(seed)  # noqa: S311 - not used for security
        ranked = sorted(
            options,
            key=lambda i: (
                0 if spice is None else abs(i.dish.spice_level - spice),
                -(i.dish.rating + luck.uniform(0, 2.5)),
            ),
        )
        # Dishes already on the plate stay if they still fit, so only the wrong ones change.
        chosen = {
            i.food: i
            for i in options
            if i.dish.id in keep and (spice is None or i.dish.spice_level == spice)
        }
        for item in ranked:
            if len(chosen) == count:
                break
            chosen.setdefault(item.food, item)

        km = self._menu.travel_km(city, home)
        return Plate(
            dishes=[self.card(i, km) for i in chosen.values()],
            exact_spice=spice is None or all(i.dish.spice_level == spice for i in chosen.values()),
        )

    def card(self, item: Item, km: dict[str, float]) -> PlateDish:
        d = item.dish
        return PlateDish(
            id=d.id,
            food=item.food,
            name=d.name,
            restaurant=item.restaurant.name,
            price=d.price,
            minutes=self._menu.minutes(item, km),
            spice=d.spice_level,
            rating=d.rating,
            veg_type=d.veg_type,
            allergens=sorted(d.allergens),
        )

    def instead_of(
        self,
        dish_id: str,
        rules: Rules,
        *,
        restaurant_id: str,
        home: Point | None,
        skip: Collection[str] = (),
        count: int = 3,
    ) -> list[PlateDish]:
        """The closest dishes that are safe: the same food first, then the same restaurant, then
        a similar price and spice."""
        wanted = self._menu.by_id.get(dish_id)
        if wanted is None:
            return []
        dish = wanted.dish

        def how_different(item: Item) -> tuple[bool, bool, float]:
            price = abs(item.dish.price - dish.price) / dish.price
            spice = abs(item.dish.spice_level - dish.spice_level) / 5
            return item.food != wanted.food, item.restaurant.id != restaurant_id, price + spice

        safe = (i for i in self._safe(rules) if i.dish.id != dish_id and i.food not in skip)
        return self._different_foods(sorted(safe, key=how_different), rules.city, home, count)

    def more_from(
        self,
        restaurant_id: str,
        rules: Rules,
        *,
        skip: Collection[str],
        at_most: int | None,
        home: Point | None,
        count: int = 8,
    ) -> list[PlateDish]:
        """The best other foods of one restaurant, inside what is left of the budget."""
        found = [
            i
            for i in self._safe(rules)
            if i.restaurant.id == restaurant_id
            and i.food not in skip
            and (at_most is None or i.dish.price <= at_most)
        ]
        found.sort(key=lambda i: (-i.dish.rating, i.dish.price))
        return self._different_foods(found, rules.city, home, count)

    def _safe(self, rules: Rules) -> list[Item]:
        if rules.city not in self._menu.cities:
            return []
        return [
            i for i in self._menu.on_sale(rules.city) if is_safe(i.dish, rules.diet, rules.avoid)
        ]

    def _different_foods(
        self, items: list[Item], city: str, home: Point | None, count: int
    ) -> list[PlateDish]:
        chosen: dict[str, Item] = {}
        for item in items:
            if len(chosen) == count:
                break
            chosen.setdefault(item.food, item)
        km = self._menu.travel_km(city, home)
        return [self.card(i, km) for i in chosen.values()]

    def foods(self, *, city: str, diet: Diet, avoid: Collection[Allergen]) -> list[FoodCard]:
        here: dict[str, list[Item]] = {}
        for item in self._menu.on_sale(city):
            here.setdefault(item.food, []).append(item)
        return [
            self._food_card(food, name, here.get(food, []), diet, avoid)
            for food, name in self._menu.foods.items()
        ]

    @staticmethod
    def _food_card(
        food: str, name: str, items: list[Item], diet: Diet, avoid: Collection[Allergen]
    ) -> FoodCard:
        dishes = [i.dish for i in items]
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
            food=food,
            name=name,
            blocked=blocked,
            blocked_by=by,
            from_price=min((d.price for d in safe), default=None),
        )
