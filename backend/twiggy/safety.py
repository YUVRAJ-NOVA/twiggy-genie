"""Decides whether a person may be offered a dish. Everything else asks this file.

Postgres repeats the same rule on every dish that goes into a cart (`is_safe` in the cart
migration), and a test compares the two for every dish, diet and set of allergens.
"""

from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

from twiggy.dataset import Allergen, Dish, Restaurant, VegType


class Diet(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


_ALLOWED: dict[Diet, frozenset[VegType]] = {
    Diet.VEG: frozenset({VegType.VEG}),
    Diet.JAIN: frozenset({VegType.VEG}),
    Diet.EGGETARIAN: frozenset({VegType.VEG, VegType.EGG}),
    Diet.NONVEG: frozenset(VegType),
}


def fits_diet(dish: Dish, diet: Diet) -> bool:
    return dish.veg_type in _ALLOWED[diet] and (diet is not Diet.JAIN or dish.jain_friendly)


def is_safe(dish: Dish, diet: Diet, avoid: Collection[Allergen]) -> bool:
    return fits_diet(dish, diet) and dish.allergens.isdisjoint(avoid)


def is_looser(new: Diet, *, than: Diet) -> bool:
    """True if the new diet allows food that the old one does not."""
    order = [Diet.JAIN, Diet.VEG, Diet.EGGETARIAN, Diet.NONVEG]
    return order.index(new) > order.index(than)


@dataclass(frozen=True, slots=True)
class Rules:
    """What one order must respect. A rule can be made stricter here, never looser."""

    diet: Diet
    avoid: frozenset[Allergen]
    city: str

    def stricter(self, diet: Diet | None, avoid: Collection[Allergen]) -> "Rules":
        return Rules(
            self.diet if diet is None or is_looser(diet, than=self.diet) else diet,
            self.avoid | set(avoid),
            self.city,
        )


class Reason(StrEnum):
    ALLERGEN = "allergen"
    DIET = "diet"
    OTHER_CITY = "other_city"
    CLOSED = "closed"


class Problem(BaseModel):
    """Why this dish cannot be ordered now."""

    reason: Reason
    allergens: list[Allergen] = []
    detail: str


def problems(dish: Dish, restaurant: Restaurant, rules: Rules) -> list[Problem]:
    """Asked when a dish is added, whenever the cart is shown, and again before an order.

    The most dangerous problem comes first.
    """
    found: list[Problem] = []
    if bad := sorted(dish.allergens & rules.avoid):
        names = " and ".join(a.replace("_", " ") for a in bad)
        found.append(
            Problem(reason=Reason.ALLERGEN, allergens=bad, detail=f"{dish.name} contains {names}.")
        )
    if not fits_diet(dish, rules.diet):
        found.append(
            Problem(reason=Reason.DIET, detail=f"{dish.name} does not fit a {rules.diet} diet.")
        )
    if restaurant.city != rules.city:
        found.append(
            Problem(
                reason=Reason.OTHER_CITY,
                detail=f"{restaurant.name} is in {restaurant.city}, not in {rules.city}.",
            )
        )
    if not restaurant.is_open:
        found.append(Problem(reason=Reason.CLOSED, detail=f"{restaurant.name} is closed now."))
    return found
