from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from twiggy.api.deps import OpenCounter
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


@router.get("/health")
async def health() -> Health:
    """Used by the hosting service to check that the server is alive."""
    return Health()


@router.get("/api/status")
async def status(
    counter: OpenCounter,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Status:
    dataset = counter.menu.dataset
    return Status(
        environment=settings.environment,
        restaurants=len(dataset.restaurants),
        open_restaurants=sum(r.is_open for r in dataset.restaurants),
        dishes=len(dataset.dishes),
        cities=list(counter.menu.cities),
    )
