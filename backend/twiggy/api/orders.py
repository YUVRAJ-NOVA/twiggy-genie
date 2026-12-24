"""The bill, placing an order and looking at old ones."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from twiggy.api.deps import Engine, OpenCounter, SomePerson
from twiggy.orders import (
    Bill,
    Order,
    OrderRefusal,
    OrderRefused,
    list_orders,
    place,
    preview,
    read_order,
)

router = APIRouter(prefix="/api", tags=["orders"])

REFUSALS: dict[int | str, dict[str, Any]] = {409: {"model": OrderRefusal}}


class Placing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: Annotated[str, Field(min_length=1, max_length=100)]
    approved_total: Annotated[int | None, Field(gt=0)] = None
    """Only after a refusal with `ask_again`, and only if the person said yes to this amount."""


def _no(problem: OrderRefused) -> JSONResponse:
    return JSONResponse(problem.refusal.model_dump(mode="json"), 409)


@router.post("/cart/preview", response_model=Bill, responses=REFUSALS)
async def show_bill(
    engine: Engine, counter: OpenCounter, person: SomePerson
) -> Bill | JSONResponse:
    try:
        return await preview(engine, counter, person)
    except OrderRefused as problem:
        return _no(problem)


@router.post("/orders", status_code=201, response_model=Order, responses=REFUSALS)
async def place_order(
    engine: Engine, counter: OpenCounter, person: SomePerson, placing: Placing
) -> Order | JSONResponse:
    try:
        return await place(engine, counter, person, placing.confirmation_id, placing.approved_total)
    except OrderRefused as problem:
        return _no(problem)


@router.get("/orders")
async def orders(engine: Engine, person: SomePerson) -> list[Order]:
    return await list_orders(engine, person, count=20)


@router.get("/orders/{order_id}")
async def one_order(
    engine: Engine, person: SomePerson, order_id: Annotated[str, Path(pattern="^TW[0-9A-Z]{8}$")]
) -> Order:
    order = await read_order(engine, person, order_id)
    if order is None:
        raise HTTPException(404, "There is no such order.")
    return order
