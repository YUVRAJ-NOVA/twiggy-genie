from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from twiggy.api.deps import City, Home, OpenCounter
from twiggy.dataset import Allergen
from twiggy.explore import FoodCard, Plate, RestaurantCard, RestaurantMenu
from twiggy.safety import Diet

router = APIRouter(prefix="/api", tags=["explore"])


Avoid = Annotated[list[Allergen], Query(default_factory=list)]


@router.get("/plate")
async def plate(
    counter: OpenCounter,
    city: City,
    diet: Diet,
    avoid: Avoid,
    home: Home,
    spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    count: Annotated[int, Query(ge=1, le=12)] = 6,
    seed: Annotated[int, Query(ge=0, le=2**31)] = 0,
    food: Annotated[str | None, Query(max_length=60)] = None,
    keep: Annotated[list[str] | None, Query(max_length=12)] = None,
    skip: Annotated[list[str] | None, Query(max_length=60)] = None,
) -> Plate:
    """A few different foods that are safe for this person, closest to the spice they want."""
    return counter.explorer.plate(
        city=city,
        diet=diet,
        avoid=avoid,
        spice=spice,
        count=count,
        seed=seed,
        food=food,
        keep=keep or (),
        skip=skip or (),
        home=home,
    )


@router.get("/foods")
async def foods(counter: OpenCounter, city: City, diet: Diet, avoid: Avoid) -> list[FoodCard]:
    """Every food on Twiggy, and why it is blocked for this person if it is."""
    return counter.explorer.foods(city=city, diet=diet, avoid=avoid)


@router.get("/restaurants")
async def restaurants(
    counter: OpenCounter, city: City, diet: Diet, avoid: Avoid, home: Home
) -> list[RestaurantCard]:
    """Every restaurant of the city, closed ones too, with what this person can have there."""
    return counter.explorer.restaurants(city=city, diet=diet, avoid=avoid, home=home)


@router.get("/menu/{id}")
async def menu(
    counter: OpenCounter,
    id: Annotated[str, Path(pattern=r"^[RD]\d{3,4}$")],
    diet: Diet,
    avoid: Avoid,
    home: Home,
) -> RestaurantMenu:
    """Every dish of one restaurant with all sizes, or of the restaurant that sells this dish."""
    found = counter.explorer.menu_of(id, diet=diet, avoid=avoid, home=home)
    if found is None:
        raise HTTPException(404, "There is no such restaurant.")
    return found
