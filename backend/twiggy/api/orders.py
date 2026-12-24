"""The bill, and everything that can happen to an order."""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from twiggy.api.deps import Engine, OpenCounter, SomePerson, rings
from twiggy.orders import (
    ORDER_ID,
    Bill,
    NoSuchOrder,
    Order,
    OrderRefusal,
    OrderRefused,
    cancel,
    go_on,
    hold,
    list_orders,
    place,
    preview,
    read_order,
)


class Placing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: Annotated[str, Field(min_length=1, max_length=100)]
    approved_total: Annotated[int | None, Field(gt=0)] = None
    """Only after a refusal with `ask_again`, and only if the person said yes to this amount."""


class Holding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replace_cart: bool = False
    """True only after the person agreed to empty a cart that is meant for another order."""


class GoingOn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_now: bool = False


OrderId = Annotated[str, Path(pattern=ORDER_ID)]


class SaysNo(APIRoute):
    """Every endpoint here says no in the same way."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        answer = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await answer(request)
            except OrderRefused as problem:
                return JSONResponse(problem.refusal.model_dump(mode="json"), 409)
            except NoSuchOrder:
                # The same answer for "does not exist" and "belongs to someone else".
                return JSONResponse({"detail": "There is no such order."}, 404)

        return handler


router = APIRouter(
    prefix="/api",
    tags=["orders"],
    dependencies=[Depends(rings)],
    route_class=SaysNo,
    responses={409: {"model": OrderRefusal}},
)


@router.post("/cart/preview")
async def show_bill(engine: Engine, counter: OpenCounter, person: SomePerson) -> Bill:
    """Shows what would be ordered, or what would change, and orders nothing."""
    return await preview(engine, counter, person)


@router.post("/orders", status_code=201)
async def place_order(
    engine: Engine, counter: OpenCounter, person: SomePerson, placing: Placing
) -> Order:
    """Places the order, or changes the order that the cart was opened from."""
    return await place(engine, counter, person, placing.confirmation_id, placing.approved_total)


@router.get("/orders")
async def orders(engine: Engine, counter: OpenCounter, person: SomePerson) -> list[Order]:
    return await list_orders(engine, counter, person, count=20)


@router.get("/orders/{order_id}")
async def one_order(
    engine: Engine, counter: OpenCounter, person: SomePerson, order_id: OrderId
) -> Order:
    return await read_order(engine, counter, person, order_id)


@router.post("/orders/{order_id}/hold")
async def hold_order(
    engine: Engine, counter: OpenCounter, person: SomePerson, order_id: OrderId, holding: Holding
) -> Order:
    """The kitchen waits while the dishes are changed in the cart."""
    return await hold(engine, counter, person, order_id, replace_cart=holding.replace_cart)


@router.post("/orders/{order_id}/go-on")
async def let_order_go_on(
    engine: Engine, counter: OpenCounter, person: SomePerson, order_id: OrderId, going: GoingOn
) -> Order:
    """Keeps the order as it is."""
    return await go_on(engine, counter, person, order_id, start_now=going.start_now)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(
    engine: Engine, counter: OpenCounter, person: SomePerson, order_id: OrderId
) -> Order:
    return await cancel(engine, counter, person, order_id)
