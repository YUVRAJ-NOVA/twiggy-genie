"""The cart of one person. The same functions will serve the AI assistants over MCP."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from twiggy.api.deps import Engine, OpenCounter, SomePerson, rings
from twiggy.carts import (
    Cart,
    NoSuchDish,
    Refusal,
    Refused,
    empty_cart,
    put_dish,
    read_cart,
    take_extra_care,
)
from twiggy.dataset import Allergen
from twiggy.safety import Diet

router = APIRouter(prefix="/api/cart", tags=["cart"], dependencies=[Depends(rings)])

DISH = r"^D[0-9]{4}$"
DishId = Annotated[str, Field(pattern=DISH)]
RestaurantId = Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
REFUSALS: dict[int | str, dict[str, Any]] = {409: {"model": Refusal}}


class Amount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: Annotated[int, Field(ge=0, le=100)]
    """How many the cart should hold afterwards. 0 takes the dish out."""
    instead_of: DishId | None = None
    leaving: RestaurantId | None = None
    """The restaurant whose dishes may be dropped, after the person said yes."""


class ExtraCare(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet | None = None
    avoid: set[Allergen] = set()


@router.get("")
async def cart(engine: Engine, counter: OpenCounter, person: SomePerson) -> Cart:
    """Checked again on every look, with the reason if a dish cannot be ordered any more."""
    return await read_cart(engine, counter, person)


@router.put("/dishes/{dish_id}", response_model=Cart, responses=REFUSALS)
async def put(
    engine: Engine,
    counter: OpenCounter,
    person: SomePerson,
    dish_id: Annotated[str, Path(pattern=DISH)],
    amount: Amount,
) -> Cart | JSONResponse:
    try:
        return await put_dish(
            engine,
            counter,
            person,
            dish_id,
            amount.quantity,
            instead_of=amount.instead_of,
            leaving=amount.leaving,
        )
    except NoSuchDish:
        raise HTTPException(404, "There is no such dish.") from None
    except Refused as problem:
        return JSONResponse(problem.refusal.model_dump(mode="json"), 409)


@router.patch("")
async def extra_care(
    engine: Engine, counter: OpenCounter, person: SomePerson, care: ExtraCare
) -> Cart:
    """For this order only, and only stricter: "my friend cannot have egg"."""
    return await take_extra_care(engine, counter, person, care.diet, care.avoid)


@router.delete("")
async def empty(engine: Engine, counter: OpenCounter, person: SomePerson) -> Cart:
    return await empty_cart(engine, counter, person)
