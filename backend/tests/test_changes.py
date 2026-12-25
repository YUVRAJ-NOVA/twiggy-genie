"""Holding, changing and cancelling an order, the clock behind the status, and the money."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx2 as httpx
import pytest
from people import test_user
from shopping import Shopper, dishes, plain
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Person
from twiggy.db import session_scope, user_scope
from twiggy.live import LOOK_AGAIN, Bell, news
from twiggy.main import app
from twiggy.settings import get_settings

pytestmark = pytest.mark.anyio

BY_PRICE = sorted(dishes("Pune", plain), key=lambda d: d.price)
CHEAP, OTHER = next(
    (one, two)
    for one in BY_PRICE
    for two in BY_PRICE
    if one.restaurant_id == two.restaurant_id and one.name != two.name and one.price < two.price
)
ELSEWHERE = next(d for d in BY_PRICE if d.restaurant_id != CHEAP.restaurant_id)


async def ordered(shopper: Shopper, quantity: int = 1) -> dict[str, Any]:
    await shopper.put(CHEAP, quantity)
    answer = await shopper.place((await shopper.bill())["confirmation_id"])
    assert answer.status_code == 201, answer.text
    order: dict[str, Any] = answer.json()
    return order


async def do(shopper: Shopper, order: dict[str, Any], what: str, **body: Any) -> httpx.Response:
    return await shopper.client.post(
        f"/api/orders/{order['id']}/{what}", headers=shopper.headers, json=body
    )


async def look(shopper: Shopper, order: dict[str, Any]) -> dict[str, Any]:
    answer = await shopper.client.get(f"/api/orders/{order['id']}", headers=shopper.headers)
    found: dict[str, Any] = answer.json()
    return found


async def pass_time(engine: AsyncEngine, order: dict[str, Any], seconds: float) -> None:
    """Moves the order into the past, which is the same as waiting."""
    async with session_scope(engine) as session:
        await session.execute(
            text("""
                UPDATE orders SET placed_at = placed_at - make_interval(secs => :s),
                                  kitchen_at = kitchen_at - make_interval(secs => :s)
                WHERE id = :id
            """),
            {"s": seconds, "id": order["id"]},
        )


def money(order: dict[str, Any]) -> list[tuple[str, int]]:
    return [(p["reason"], p["amount"]) for p in order["payments"]]


async def who(shopper: Shopper) -> Person:
    token = shopper.headers["Authorization"].removeprefix("Bearer ")
    person: Person = await app.state.keeper.let_in(token)
    return person


# ---------- the clock ----------


async def test_an_order_moves_on_by_itself(ravi: Shopper, engine: AsyncEngine) -> None:
    """Nobody has to do anything: no worker, no update. So a restart cannot stop an order."""
    first = await ordered(ravi)
    assert first["status"] == "PLACED"
    assert 175 <= first["change_seconds_left"] <= 180
    assert first["minutes_left"] == first["minutes"]
    minute = first["seconds_per_minute"]
    seen = []
    for later in (182, 180 + 1.5 * minute, 180 + (first["minutes"] - 0.5) * minute, 3000):
        order = await ordered(ravi)
        await pass_time(engine, order, later)
        now = await look(ravi, order)
        seen.append(now["status"])
        assert now["can_change"] is False
        assert now["can_cancel"] == (now["status"] == "ACCEPTED")
        assert now["minutes_left"] <= first["minutes"]
    assert seen == ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    names = list(first["times"])
    assert names == ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert sorted(first["times"].values()) == list(first["times"].values())


# ---------- cancel ----------


async def test_cancelling_gives_all_the_money_back_once(ravi: Shopper) -> None:
    order = await ordered(ravi, 2)
    assert money(order) == [("order", CHEAP.price * 2)]
    answers = await asyncio.gather(*(do(ravi, order, "cancel") for _ in range(8)))
    assert {a.status_code for a in answers} == {200}
    now = await look(ravi, order)
    assert now["status"] == "CANCELLED"
    assert money(now) == [("order", CHEAP.price * 2), ("cancel", -CHEAP.price * 2)]
    assert now["refunded"] == CHEAP.price * 2


@pytest.mark.parametrize("what", ["cancel", "hold", "go-on"])
async def test_too_late(ravi: Shopper, engine: AsyncEngine, what: str) -> None:
    order = await ordered(ravi)
    await pass_time(engine, order, 200)
    answer = await do(ravi, order, what)
    assert answer.status_code == 409
    assert answer.json()["reason"] == "too_late"
    assert "cooking" in answer.json()["detail"]
    assert money(await look(ravi, order)) == [("order", CHEAP.price)]


@pytest.mark.parametrize("what", ["cancel", "hold", "go-on"])
async def test_nobody_touches_the_order_of_someone_else(
    client: httpx.AsyncClient, ravi: Shopper, what: str
) -> None:
    order = await ordered(ravi)
    stranger = Shopper(client, await test_user(client))
    assert (await do(stranger, order, what)).status_code == 404
    assert (await look(ravi, order))["status"] == "PLACED"


# ---------- hold and change ----------


async def test_holding_gives_the_dishes_back_to_the_cart(ravi: Shopper) -> None:
    order = await ordered(ravi, 2)
    held = (await do(ravi, order, "hold")).json()
    assert held["on_hold"]
    assert held["status"] == "PLACED"
    assert 290 <= held["change_seconds_left"] <= 300, "five minutes from the moment of ordering"
    cart = await ravi.cart()
    assert [(line["dish_id"], line["quantity"]) for line in cart["lines"]] == [(CHEAP.id, 2)]
    assert cart["changing"]["order_id"] == order["id"]
    assert cart["changing"]["paid"] == CHEAP.price * 2
    again = await do(ravi, order, "hold")
    assert again.json()["change_seconds_left"] <= 300, "asking again gives no extra time"


@pytest.mark.parametrize(("dish", "quantity"), [(OTHER, 1), (CHEAP, 3), (CHEAP, 1)])
async def test_only_the_difference_is_paid(ravi: Shopper, dish: Any, quantity: int) -> None:
    order = await ordered(ravi, 2)
    paid, new = CHEAP.price * 2, dish.price * quantity
    await do(ravi, order, "hold")
    await ravi.put(dish, quantity, instead_of=CHEAP.id)
    bill = await ravi.bill()
    assert bill["change"] == {"order_id": order["id"], "paid": paid, "difference": new - paid}
    assert money(await look(ravi, order)) == [("order", paid)], "a bill moves no money"
    answer = await ravi.place(bill["confirmation_id"])
    assert answer.status_code == 201, answer.text
    changed = answer.json()
    assert changed["id"] == order["id"], "still the same order"
    assert (changed["total"], changed["on_hold"]) == (new, False)
    assert [(line["dish_id"], line["quantity"]) for line in changed["lines"]] == [
        (dish.id, quantity)
    ]
    assert money(changed) == [("order", paid)] + ([("change", new - paid)] if new != paid else [])
    assert len(await ravi.orders()) == 1
    cart = await ravi.cart()
    assert (cart["lines"], cart["changing"]) == ([], None)
    # Everything that was paid comes back, not only the first amount.
    cancelled = (await do(ravi, order, "cancel")).json()
    assert sum(p["amount"] for p in cancelled["payments"]) == 0
    assert cancelled["refunded"] >= new


async def test_a_change_stays_with_the_restaurant(ravi: Shopper) -> None:
    order = await ordered(ravi)
    await do(ravi, order, "hold")
    refusal = await ravi.put(ELSEWHERE)
    assert refusal.json()["reason"] == "changing_order"
    # Not even with a yes to emptying the cart, or with an empty cart.
    forced = await ravi.put(ELSEWHERE, leaving=CHEAP.restaurant_id)
    assert forced.json()["reason"] == "changing_order"
    await ravi.put(CHEAP, 0)
    assert (await ravi.put(ELSEWHERE)).json()["reason"] == "changing_order"
    nothing_left = await ravi.preview()
    assert nothing_left.json()["reason"] == "empty_cart"
    assert "cancel" in nothing_left.json()["detail"]
    assert (await ravi.put(OTHER)).status_code == 200


async def test_doing_nothing_keeps_the_order(ravi: Shopper, engine: AsyncEngine) -> None:
    order = await ordered(ravi)
    await do(ravi, order, "hold")
    await ravi.put(CHEAP, 5)
    bill = await ravi.bill()
    await pass_time(engine, order, 301)
    now = await look(ravi, order)
    assert now["status"] == "ACCEPTED"
    assert now["lines"][0]["quantity"] == 1
    cart = await ravi.cart()
    assert (cart["lines"], cart["changing"]) == ([], None), "the rest is no second order"
    assert (await ravi.place(bill["confirmation_id"])).status_code == 409
    # The next dish starts a normal new cart, from any restaurant.
    fresh = (await ravi.put(ELSEWHERE)).json()
    assert (fresh["count"], fresh["changing"]) == (1, None)
    assert len(await ravi.orders()) == 1


@pytest.mark.parametrize("way", ["go-on", "empty the cart"])
async def test_changing_ones_mind_about_the_change(ravi: Shopper, way: str) -> None:
    order = await ordered(ravi)
    await do(ravi, order, "hold")
    await ravi.put(CHEAP, 4)
    if way == "go-on":
        assert (await do(ravi, order, "go-on")).status_code == 200
    else:
        await ravi.client.delete("/api/cart", headers=ravi.headers)
    now = await look(ravi, order)
    assert (now["on_hold"], now["lines"][0]["quantity"]) == (False, 1)
    assert 170 <= now["change_seconds_left"] <= 180, "back to the normal three minutes"
    assert (await ravi.cart())["changing"] is None


async def test_the_kitchen_can_start_at_once(ravi: Shopper) -> None:
    order = await ordered(ravi)
    now = (await do(ravi, order, "go-on", start_now=True)).json()
    assert now["status"] == "ACCEPTED"
    assert (await do(ravi, order, "hold")).json()["reason"] == "too_late"


async def test_a_cart_for_something_else_is_not_thrown_away(ravi: Shopper) -> None:
    order = await ordered(ravi)
    await ravi.put(ELSEWHERE)
    refusal = await do(ravi, order, "hold")
    assert refusal.json()["reason"] == "cart_not_empty"
    assert (await ravi.cart())["lines"][0]["dish_id"] == ELSEWHERE.id
    assert not (await look(ravi, order))["on_hold"]
    assert (await do(ravi, order, "hold", replace_cart=True)).json()["on_hold"]


async def test_two_open_orders(ravi: Shopper) -> None:
    one, two = await ordered(ravi), await ordered(ravi, 2)
    await do(ravi, one, "hold")
    await do(ravi, two, "hold")
    assert not (await look(ravi, one))["on_hold"], "only one order is being changed"
    cart = await ravi.cart()
    assert (cart["changing"]["order_id"], cart["count"]) == (two["id"], 2)


async def test_a_bill_for_a_change_opens_no_new_order(ravi: Shopper) -> None:
    order = await ordered(ravi)
    await do(ravi, order, "hold")
    await ravi.put(CHEAP, 2)
    bill = await ravi.bill()
    await do(ravi, order, "go-on")
    await ravi.put(CHEAP, 2)  # The same dishes, but now for a new order.
    assert (await ravi.place(bill["confirmation_id"])).json()["reason"] == "changed"
    assert len(await ravi.orders()) == 1


async def test_used_ids_find_the_order_after_a_change(ravi: Shopper) -> None:
    await ravi.put(CHEAP)
    first = await ravi.bill()
    order = (await ravi.place(first["confirmation_id"])).json()
    await do(ravi, order, "hold")
    await ravi.put(CHEAP, 2)
    second = await ravi.bill()
    await ravi.place(second["confirmation_id"])
    for bill in (first, second):
        again = (await ravi.place(bill["confirmation_id"])).json()
        assert again["reason"] == "already_ordered"
        assert again["order"]["id"] == order["id"]


async def test_a_large_change_is_asked_again(client: httpx.AsyncClient) -> None:
    rich = Shopper(client, await test_user(client, budget=None))
    order = await ordered(rich)
    await do(rich, order, "hold")
    await rich.put(CHEAP, 2000 // CHEAP.price + 1)
    bill = await rich.bill()
    no = await rich.place(bill["confirmation_id"], approved_total=bill["total"])
    assert no.json()["reason"] == "ask_again"
    yes = await rich.place(bill["confirmation_id"], approved_total=bill["total"])
    assert yes.json()["total"] == bill["total"]


# ---------- a new allergy after ordering ----------


async def test_a_new_allergy_warns_and_is_left_out_of_the_change(asha: Shopper) -> None:
    milky = next(
        d
        for d in dishes("Pune", lambda d: d.veg_type == "veg" and "dairy" in d.allergens)
        if d.price < 400
    )
    await asha.put(milky)
    order = (await asha.place((await asha.bill())["confirmation_id"])).json()
    assert order["warnings"] == []
    await asha.client.patch("/api/me", headers=asha.headers, json={"allergens": ["dairy"]})
    assert "dairy" in (await look(asha, order))["warnings"][0]
    await do(asha, order, "hold")
    cart = await asha.cart()
    assert cart["lines"] == []
    assert cart["changing"]["order_id"] == order["id"]
    assert all("dairy" not in d["allergens"] for d in cart["more"])


# ---------- Postgres itself ----------


async def test_postgres_guards_the_changes_too(ravi: Shopper, engine: AsyncEngine) -> None:
    """As if every check in our Python were gone."""
    order = await ordered(ravi)
    me = await who(ravi)

    async def by_hand(*steps: str) -> None:
        async with user_scope(engine, me.id) as session:
            for step in steps:
                await session.execute(text(step))

    for step, why in (
        ("UPDATE orders SET total = 1", "no valid confirmation"),
        ("UPDATE orders SET address = '221B Baker Street'", "no valid confirmation"),
        ("UPDATE orders SET kitchen_at = now() + interval '6 minutes'", "hold an order that long"),
        ("UPDATE orders SET seconds_per_minute = 60", "permission denied"),
        (
            "INSERT INTO order_items (order_id, revision, dish_id, user_id, place, name, food, "  # noqa: S608
            "veg_type, allergens, quantity, price) SELECT order_id, 1, "
            f"'{OTHER.id}', user_id, 9, 'x', 'x', 'veg', '{{}}', 1, {OTHER.price} FROM order_items",
            "do not add up",
        ),
    ):
        with pytest.raises(DBAPIError, match=why):
            await by_hand(step)
    # A cancellation cannot smuggle in a higher total to be refunded.
    await by_hand("UPDATE orders SET cancelled_at = now(), total = 99999")
    now = await look(ravi, order)
    assert money(now) == [("order", CHEAP.price), ("cancel", -CHEAP.price)]
    for step in (
        "UPDATE orders SET cancelled_at = NULL",
        "UPDATE orders SET cancelled_at = now()",
        "UPDATE orders SET kitchen_at = now()",
    ):
        with pytest.raises(DBAPIError, match="cancelled"):
            await by_hand(step)
    late = await ordered(ravi)
    await pass_time(engine, late, 200)
    with pytest.raises(DBAPIError, match="cooking"):
        await by_hand(f"UPDATE orders SET cancelled_at = now() WHERE id = '{late['id']}'")  # noqa: S608


# ---------- live ----------


@pytest.fixture
async def stream(ravi: Shopper, engine: AsyncEngine) -> AsyncIterator[tuple[Any, Person]]:
    person = await who(ravi)
    counter = await app.state.kitchen.open()
    source = news(engine, counter, person, app.state.bell)
    yield source, person
    await source.aclose()


async def test_an_open_page_hears_about_everything(
    ravi: Shopper, stream: tuple[Any, Person], client: httpx.AsyncClient
) -> None:
    source, _ = stream

    async def hear() -> Any:
        return await asyncio.wait_for(anext(source), 5)

    assert (await hear()).orders == []
    waiting = asyncio.create_task(hear())
    await asyncio.sleep(0.05)
    await ravi.put(CHEAP)
    assert (await waiting).changed

    waiting = asyncio.create_task(hear())
    await asyncio.sleep(0.05)
    stranger = Shopper(client, await test_user(client))
    await ordered(stranger)
    assert not waiting.done(), "a stranger's order rings no bell here"
    order = (await ravi.place((await ravi.bill())["confirmation_id"])).json()
    heard = await waiting
    while not heard.orders:  # The bill rang first.
        heard = await hear()
    assert heard.orders[0].id == order["id"]


async def test_the_stream_wakes_up_for_the_next_status(
    ravi: Shopper, stream: tuple[Any, Person]
) -> None:
    source, _ = stream
    order = await ordered(ravi)
    await do(ravi, order, "go-on", start_now=True)
    status = [(await anext(source)).orders[0].status.value]
    while status[-1] != "PREPARING":
        news_item = await asyncio.wait_for(anext(source), LOOK_AGAIN)
        assert not news_item.changed
        status.append(news_item.orders[0].status.value)
    assert status == ["ACCEPTED", "PREPARING"], "one message for each step, no polling in between"


async def test_closing_the_page_forgets_the_listener(ravi: Shopper, engine: AsyncEngine) -> None:
    bell = Bell(get_settings())
    source = news(engine, await app.state.kitchen.open(), await who(ravi), bell)
    await anext(source)
    assert len(bell._listening) == 1
    await source.aclose()
    assert bell._listening == {}


async def test_a_change_made_by_another_server_is_heard(
    ravi: Shopper, stream: tuple[Any, Person], engine: AsyncEngine
) -> None:
    """Nothing in this process is told. Only Postgres knows."""
    source, person = stream
    await anext(source)
    waiting = asyncio.create_task(anext(source))
    await asyncio.sleep(0.05)
    async with session_scope(engine) as elsewhere:
        await elsewhere.execute(text("INSERT INTO carts (user_id) VALUES (:id)"), {"id": person.id})
        await asyncio.sleep(0.2)
        assert not waiting.done(), "not before it is saved"
    assert (await asyncio.wait_for(waiting, 5)).changed


async def test_a_page_survives_a_database_that_fell_asleep(
    ravi: Shopper, stream: tuple[Any, Person], engine: AsyncEngine
) -> None:
    source, _ = stream
    await anext(source)
    waiting = asyncio.create_task(anext(source))
    await asyncio.sleep(0.05)
    async with session_scope(engine) as session:
        await session.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE query LIKE 'LISTEN%' AND datname = current_database()"
            )
        )
    await asyncio.wait_for(waiting, 5)
    waiting = asyncio.create_task(anext(source))
    await asyncio.sleep(0.05)
    await ravi.put(CHEAP)
    assert (await asyncio.wait_for(waiting, 5)).changed, "the wire was repaired"
