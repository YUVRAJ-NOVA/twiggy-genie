from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from twiggy.dataset import Dataset
from twiggy.kitchen import Kitchen
from twiggy.settings import Settings, get_settings

router = APIRouter(tags=["status"])


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Status(BaseModel):
    environment: str
    restaurants: int
    open_restaurants: int
    dishes: int
    cities: list[str]


async def get_dataset(request: Request) -> Dataset:
    kitchen: Kitchen = request.app.state.kitchen
    dataset, _ = await kitchen.menu()
    return dataset


@router.get("/health")
async def health() -> Health:
    """Used by the hosting service to check that the server is alive."""
    return Health()


@router.get("/api/status")
async def status(
    dataset: Annotated[Dataset, Depends(get_dataset)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Status:
    return Status(
        environment=settings.environment,
        restaurants=len(dataset.restaurants),
        open_restaurants=sum(r.is_open for r in dataset.restaurants),
        dishes=len(dataset.dishes),
        cities=sorted({r.city for r in dataset.restaurants}),
    )
