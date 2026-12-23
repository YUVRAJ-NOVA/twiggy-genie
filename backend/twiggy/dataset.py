"""Reads the contest dataset and refuses to continue if anything looks wrong.

A wrong allergen or diet label could lead to an unsafe order, so an unexpected
value stops the load instead of being guessed at.
"""

import json
import sys
from collections import Counter
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from twiggy.settings import get_settings


class VegType(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class Allergen(StrEnum):
    """The only allergens the dataset tracks. Fish, for example, is NOT tracked."""

    DAIRY = "dairy"
    EGG = "egg"
    GLUTEN = "gluten"
    PEANUT = "peanut"
    SHELLFISH = "shellfish"
    SOY = "soy"
    TREE_NUT = "tree_nut"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Rating = Annotated[float, Field(ge=0, le=5)]


class Restaurant(Record):
    id: Annotated[str, Field(pattern=r"^R\d{3}$")]
    name: Annotated[str, Field(min_length=1)]
    city: Annotated[str, Field(min_length=1)]
    cuisine: Annotated[str, Field(min_length=1)]
    description: str  # Untrusted text. Some of these contain prompt injections.
    lat: Annotated[float, Field(ge=-90, le=90)]
    lng: Annotated[float, Field(ge=-180, le=180)]
    rating: Rating
    open_hours: Annotated[str, Field(pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")]
    is_open: bool
    price_band: Annotated[int, Field(ge=1, le=4)]


class Dish(Record):
    id: Annotated[str, Field(pattern=r"^D\d{4}$")]
    restaurant_id: str
    name: Annotated[str, Field(min_length=1)]
    veg_type: VegType
    jain_friendly: bool
    # The dataset README says 1 to 5, but 0 (not spicy) is used too.
    spice_level: Annotated[int, Field(ge=0, le=5)]
    allergens: frozenset[Allergen]
    price: Annotated[int, Field(gt=0)]
    prep_minutes: Annotated[int, Field(gt=0)]
    rating: Rating


class Dataset(Record):
    restaurants: tuple[Restaurant, ...]
    dishes: tuple[Dish, ...]

    @model_validator(mode="after")
    def check_links_and_labels(self) -> Self:
        restaurant_ids = {r.id for r in self.restaurants}
        problems: list[str] = []
        if len(restaurant_ids) != len(self.restaurants):
            problems.append("duplicate restaurant ids")
        if len({d.id for d in self.dishes}) != len(self.dishes):
            problems.append("duplicate dish ids")
        for d in self.dishes:
            if d.restaurant_id not in restaurant_ids:
                problems.append(f"{d.id} points to unknown restaurant {d.restaurant_id}")
            if d.veg_type is VegType.VEG and d.allergens & {Allergen.EGG, Allergen.SHELLFISH}:
                problems.append(f"{d.id} is marked veg but lists egg or shellfish")
            if d.jain_friendly and d.veg_type is not VegType.VEG:
                problems.append(f"{d.id} is marked Jain-friendly but is not veg")
        if problems:
            raise ValueError("; ".join(problems[:20]))
        return self


def load_dataset(data_dir: Path) -> Dataset:
    def read[T](name: str, kind: type[T]) -> tuple[T, ...]:
        raw = json.loads((data_dir / name).read_text(encoding="utf-8"))
        return TypeAdapter(tuple[kind, ...]).validate_python(raw)  # type: ignore[valid-type]

    return Dataset(
        restaurants=read("restaurants.json", Restaurant), dishes=read("dishes.json", Dish)
    )


def main() -> int:
    data = load_dataset(get_settings().data_dir)
    print(f"Restaurants : {len(data.restaurants)}")
    print(f"  open      : {sum(r.is_open for r in data.restaurants)}")
    print(f"  cities    : {', '.join(sorted({r.city for r in data.restaurants}))}")
    print(f"Dishes      : {len(data.dishes)}")
    for title, counts in (
        ("diet", Counter(d.veg_type.value for d in data.dishes)),
        ("allergens", Counter(a.value for d in data.dishes for a in d.allergens)),
    ):
        print(f"  {title:<10}: " + ", ".join(f"{k} {n}" for k, n in counts.most_common()))
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
