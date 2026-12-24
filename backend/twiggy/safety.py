"""Decides whether a person may be offered a dish. Everything else asks this file."""

from collections.abc import Collection
from enum import StrEnum

from twiggy.dataset import Allergen, Dish, VegType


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
