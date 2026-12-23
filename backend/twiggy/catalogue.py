"""Moves restaurants and dishes between the contest files and the database."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.dataset import Dataset, Dish, Restaurant
from twiggy.explore import food_name, slug
from twiggy.tables import DishRow, RestaurantRow

BATCH = 500


async def _upsert(
    session: AsyncSession,
    table: type[RestaurantRow] | type[DishRow],
    rows: Sequence[dict[str, Any]],
) -> None:
    for start in range(0, len(rows), BATCH):
        statement = insert(table).values(rows[start : start + BATCH])
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["id"],
                set_={key: statement.excluded[key] for key in rows[0] if key != "id"},
            )
        )


async def save_catalogue(session: AsyncSession, data: Dataset) -> None:
    """Safe to run again: it updates what is there and never makes duplicates."""
    dishes = [
        d.model_dump(mode="json") | {"allergens": sorted(d.allergens), "food": slug(food_name(d))}
        for d in data.dishes
    ]
    await _upsert(session, RestaurantRow, [r.model_dump() for r in data.restaurants])
    await _upsert(session, DishRow, dishes)
    await session.execute(delete(DishRow).where(DishRow.id.not_in([d.id for d in data.dishes])))
    await session.execute(
        delete(RestaurantRow).where(RestaurantRow.id.not_in([r.id for r in data.restaurants]))
    )


async def read_catalogue(session: AsyncSession) -> Dataset:
    """Goes through the same checks as the files, so bad data cannot slip in from here either."""
    restaurants = await session.scalars(select(RestaurantRow).order_by(RestaurantRow.id))
    dishes = await session.scalars(select(DishRow).order_by(DishRow.id))
    return Dataset(
        restaurants=tuple(
            Restaurant.model_validate({k: getattr(r, k) for k in Restaurant.model_fields})
            for r in restaurants
        ),
        dishes=tuple(
            Dish.model_validate({k: getattr(d, k) for k in Dish.model_fields}) for d in dishes
        ),
    )


async def count_rows(session: AsyncSession) -> tuple[int, int]:
    restaurants = await session.scalar(select(func.count()).select_from(RestaurantRow))
    dishes = await session.scalar(select(func.count()).select_from(DishRow))
    return restaurants or 0, dishes or 0
