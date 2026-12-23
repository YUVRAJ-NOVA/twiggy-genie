from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from twiggy.dataset import Allergen
from twiggy.explore import Explorer, FoodCard, Plate
from twiggy.kitchen import Kitchen
from twiggy.safety import Diet

router = APIRouter(prefix="/api", tags=["explore"])


async def get_explorer(request: Request) -> Explorer:
    kitchen: Kitchen = request.app.state.kitchen
    _, explorer = await kitchen.menu()
    return explorer


Menu = Annotated[Explorer, Depends(get_explorer)]
Avoid = Annotated[list[Allergen], Query(default_factory=list)]


def known_city(explorer: Menu, city: str) -> str:
    if city not in explorer.cities:
        raise HTTPException(404, f"Twiggy is not in {city} yet. Try: {', '.join(explorer.cities)}")
    return city


City = Annotated[str, Depends(known_city)]


@router.get("/plate")
async def plate(
    explorer: Menu,
    city: City,
    diet: Diet,
    avoid: Avoid,
    spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    count: Annotated[int, Query(ge=1, le=12)] = 6,
    seed: Annotated[int, Query(ge=0, le=2**31)] = 0,
    food: Annotated[str | None, Query(max_length=60)] = None,
    keep: Annotated[list[str] | None, Query(max_length=12)] = None,
    skip: Annotated[list[str] | None, Query(max_length=60)] = None,
) -> Plate:
    """A few different foods that are safe for this person, closest to the spice they want."""
    return explorer.plate(
        city=city,
        diet=diet,
        avoid=avoid,
        spice=spice,
        count=count,
        seed=seed,
        food=food,
        keep=keep or (),
        skip=skip or (),
    )


@router.get("/foods")
async def foods(explorer: Menu, city: City, diet: Diet, avoid: Avoid) -> list[FoodCard]:
    """Every food on Twiggy, and why it is blocked for this person if it is."""
    return explorer.foods(city=city, diet=diet, avoid=avoid)
