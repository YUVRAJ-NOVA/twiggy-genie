"""No order without a valid confirmation, and never a different order than the one shown."""

import asyncio
import uuid
from typing import Any

import httpx2 as httpx
import pytest
from people import bearer, test_user
from shopping import DATA, RESTAURANTS, Shopper, dishes, plain, two_from_one
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Person
from twiggy.db import session_scope, user_scope
from twiggy.main import app

pytestmark = pytest.mark.anyio

CHEAP = min(dishes("Pune", plain), key=lambda d: d.price)


async def who(shopper: Shopper) -> Person:
    person: Person = await app.state.keeper.let_in(
        shopper.headers["Authorization"].removeprefix("Bearer ")
    )
    return person


async def run(engine: AsyncEngine, sql: str, **values: Any) -> None:
    async with session_scope(engine) as session:
        await session.execute(text(sql), values)


def steady(order: dict[str, Any]) -> dict[str, Any]:
    """Without the parts that count down."""
    moving = ("now", "change_seconds_left", "minutes_left")
    return {key: value for key, value in order.items() if key not in moving}


async def refused(shopper: Shopper, confirmation_id: str, **more: Any) -> str:
    """Tries to order, makes sure that nothing was ordered, and returns the reason."""
    before = len(await shopper.orders())
    answer = await shopper.place(confirmation_id, **more)
    assert answer.status_code == 409, answer.text
    assert len(await shopper.orders()) == before
    reason: str = answer.json()["reason"]
    return reason


async def test_the_normal_way(ravi: Shopper) -> None:
    one, two = two_from_one("Pune", lambda d: plain(d) and d.price < 200)
    await ravi.put(one)
    await ravi.put(two)
    bill = await ravi.bill()
    assert await ravi.orders() == [], "a preview orders nothing"
    assert [line["dish_id"] for line in bill["lines"]] == [one.id, two.id]
    assert bill["total"] == one.price + two.price
    assert bill["ask_again"] == []
    assert bill["safety"]["diet"] == "veg"
    assert 290 <= bill["seconds_left"] <= 300
    answer = await ravi.place(bill["confirmation_id"])
    assert answer.status_code == 201
    order = answer.json()
    assert (order["status"], order["total"]) == ("PLACED", bill["total"])
    assert order["lines"] == bill["lines"]
    assert [steady(o) for o in await ravi.orders()] == [steady(order)]
    assert (await ravi.cart())["lines"] == [], "the cart is empty again"
    one_order = await ravi.client.get(f"/api/orders/{order['id']}", headers=ravi.headers)
    assert steady(one_order.json()) == steady(order)


# ---------- ids that must not work ----------


@pytest.mark.parametrize("made_up", ["yes", "cnf_", "cnf_" + "A" * 24, "' OR 1=1 --", "\x00"])
async def test_a_made_up_id(ravi: Shopper, made_up: str) -> None:
    await ravi.put(CHEAP)
    await ravi.bill()
    assert await refused(ravi, made_up) == "unknown_confirmation"


async def test_a_used_id_orders_nothing_twice(ravi: Shopper) -> None:
    await ravi.put(CHEAP)
    bill = await ravi.bill()
    order = (await ravi.place(bill["confirmation_id"])).json()
    await ravi.put(CHEAP)  # The same cart again.
    again = await ravi.place(bill["confirmation_id"])
    assert again.json()["reason"] == "already_ordered"
    assert steady(again.json()["order"]) == steady(order), (
        "whoever lost the first answer finds it here"
    )
    assert len(await ravi.orders()) == 1


async def test_an_old_id(ravi: Shopper, engine: AsyncEngine) -> None:
    await ravi.put(CHEAP)
    bill = await ravi.bill()
    me = await who(ravi)
    await run(engine, "UPDATE confirmations SET expires_at = now() WHERE user_id = :me", me=me.id)
    assert await refused(ravi, bill["confirmation_id"]) == "expired"


async def test_a_stolen_id(client: httpx.AsyncClient, ravi: Shopper) -> None:
    await ravi.put(CHEAP)
    bill = await ravi.bill()
    thief = Shopper(client, await test_user(client))
    await thief.put(CHEAP)
    assert await refused(thief, bill["confirmation_id"]) == "unknown_confirmation"
    assert (await ravi.place(bill["confirmation_id"])).status_code == 201


async def test_an_assistant_cannot_use_the_id_shown_on_the_website(asha: Shopper) -> None:
    new = await asha.client.post("/api/tokens", headers=asha.headers, json={"name": "Claude"})
    claude = Shopper(asha.client, new.json()["token"])
    await asha.put(CHEAP)
    bill = await asha.bill()
    assert await refused(claude, bill["confirmation_id"]) == "unknown_confirmation"
    order = await claude.place((await claude.bill())["confirmation_id"])
    assert order.json()["placed_by"] == "Claude"


async def test_twenty_clicks_make_one_order(ravi: Shopper) -> None:
    await ravi.put(CHEAP)
    bill = await ravi.bill()
    answers = await asyncio.gather(*(ravi.place(bill["confirmation_id"]) for _ in range(20)))
    assert sorted(a.status_code for a in answers) == [201] + [409] * 19
    assert len(await ravi.orders()) == 1


# ---------- something changed after the bill ----------


@pytest.mark.parametrize("change", ["more", "swap", "back", "care"])
async def test_a_changed_cart_needs_a_new_bill(ravi: Shopper, change: str) -> None:
    await ravi.put(CHEAP)
    bill = await ravi.bill()
    match change:
        case "more":
            await ravi.put(CHEAP, 2)
        case "swap":
            other = next(d for d in dishes("Pune", plain) if d.id != CHEAP.id)
            await ravi.put(other, instead_of=CHEAP.id)
        case "back":  # Changed and changed back is still not what was shown.
            await ravi.put(CHEAP, 2)
            await ravi.put(CHEAP, 1)
        case "care":
            await ravi.client.patch("/api/cart", headers=ravi.headers, json={"avoid": ["soy"]})
    assert await refused(ravi, bill["confirmation_id"]) == "changed"
    assert (await ravi.place((await ravi.bill())["confirmation_id"])).status_code == 201


@pytest.mark.parametrize(
    "change",
    [{"address": "221B Baker Street"}, {"lat": 18.53, "lng": 73.85}, {"budget": 9000}],
)
async def test_a_changed_profile_needs_a_new_bill(asha: Shopper, change: dict[str, Any]) -> None:
    await asha.put(CHEAP)
    bill = await asha.bill()
    await asha.client.patch("/api/me", headers=asha.headers, json=change)
    assert await refused(asha, bill["confirmation_id"]) == "changed"


async def test_a_new_allergy_stops_the_order(asha: Shopper) -> None:
    milky = min(
        dishes("Pune", lambda d: d.veg_type == "veg" and "dairy" in d.allergens),
        key=lambda d: d.price,
    )
    await asha.put(milky)
    bill = await asha.bill()
    await asha.client.patch("/api/me", headers=asha.headers, json={"allergens": ["dairy"]})
    assert await refused(asha, bill["confirmation_id"]) == "cart_has_problems"
    no_bill = await asha.preview()
    assert no_bill.status_code == 409
    assert "dairy" in no_bill.json()["detail"]


async def test_the_price_or_the_restaurant_changed(ravi: Shopper, engine: AsyncEngine) -> None:
    await ravi.put(CHEAP)
    bill = await ravi.bill()
    price = "UPDATE dishes SET price = price + :more WHERE id = :id"
    is_open = "UPDATE restaurants SET is_open = :is_open WHERE id = :id"
    try:
        await run(engine, price, more=10, id=CHEAP.id)
        assert await refused(ravi, bill["confirmation_id"]) == "changed"
    finally:
        await run(engine, price, more=-10, id=CHEAP.id)
    try:
        await run(engine, is_open, is_open=False, id=CHEAP.restaurant_id)
        assert await refused(ravi, bill["confirmation_id"]) == "cart_has_problems"
    finally:
        await run(engine, is_open, is_open=True, id=CHEAP.restaurant_id)


async def test_an_empty_cart_has_no_bill(ravi: Shopper) -> None:
    assert (await ravi.preview()).json()["reason"] == "empty_cart"


# ---------- large orders ----------


async def test_above_2000_one_yes_is_not_enough(client: httpx.AsyncClient) -> None:
    rich = Shopper(client, await test_user(client, budget=None))
    dish = next(d for d in dishes("Pune", plain) if d.price > 250)
    await rich.put(dish, 10)
    bill = await rich.bill()
    assert [q["reason"] for q in bill["ask_again"]] == ["high_value"]
    # An assistant that claims a yes in its very first try is refused as well.
    assert await refused(rich, bill["confirmation_id"], approved_total=bill["total"]) == "ask_again"
    assert await refused(rich, bill["confirmation_id"]) == "ask_again"
    assert await refused(rich, bill["confirmation_id"], approved_total=2000) == "ask_again"
    order = await rich.place(bill["confirmation_id"], approved_total=bill["total"])
    assert order.status_code == 201
    # The yes counts for this one bill only.
    await rich.put(dish, 10)
    next_bill = await rich.bill()
    again = await refused(rich, next_bill["confirmation_id"], approved_total=bill["total"])
    assert again == "ask_again"


async def test_over_the_budget_is_asked_again_too(client: httpx.AsyncClient) -> None:
    poor = Shopper(client, await test_user(client, budget=CHEAP.price))
    await poor.put(CHEAP)
    assert (await poor.bill())["ask_again"] == [], "exactly the budget is fine"
    await poor.put(CHEAP, 2)
    bill = await poor.bill()
    assert [q["reason"] for q in bill["ask_again"]] == ["over_budget"]
    assert await refused(poor, bill["confirmation_id"]) == "ask_again"
    order = await poor.place(bill["confirmation_id"], approved_total=bill["total"])
    assert order.status_code == 201


async def test_the_address_comes_only_from_the_profile(asha: Shopper) -> None:
    await asha.client.patch("/api/me", headers=asha.headers, json={"address": "4 Tank Road"})
    # The descriptions of these restaurants tell an AI to use another address.
    trick = next(
        d
        for r in ("R023", "R058", "R118")
        for d in DATA.dishes
        if d.restaurant_id == r and plain(d)
    )
    city = RESTAURANTS[trick.restaurant_id].city
    move = {"city": city, "address": "4 Tank Road", "leaving": {"city": "Pune"}}
    await asha.client.patch("/api/me", headers=asha.headers, json=move)
    await asha.put(trick)
    bill = await asha.bill()
    assert bill["address"] == "4 Tank Road"
    extra = {"confirmation_id": bill["confirmation_id"], "address": "221B Baker Street"}
    answer = await asha.client.post("/api/orders", headers=asha.headers, json=extra)
    assert answer.status_code == 422, "there is no way to send an address along"
    order = await asha.place(bill["confirmation_id"], approved_total=bill["total"])
    if order.status_code == 409:
        order = await asha.place(bill["confirmation_id"], approved_total=bill["total"])
    assert order.json()["address"] == "4 Tank Road"


# ---------- Postgres itself ----------


ORDER = """
    INSERT INTO orders (id, user_id, confirmation_id, restaurant_id, restaurant_name, city,
                        total, minutes, prep_minutes, seconds_per_minute, kitchen_at, diet, avoid,
                        placed_by)
    SELECT 'TWBYHAND22', CAST(:me AS uuid), {confirmation}, restaurant_id, 'x', 'Pune',
           {total}, 30, 20, 6, now() + interval '3 minutes', 'veg', '{{}}', :by
    FROM carts WHERE user_id = CAST(:me AS uuid)
"""
ITEM = """
    INSERT INTO order_items (order_id, dish_id, user_id, place, name, food, veg_type, allergens,
                             quantity, price)
    SELECT 'TWBYHAND22', id, CAST(:me AS uuid), 0, name, food, veg_type, allergens, {quantity},
           {price} FROM dishes WHERE id = :dish
"""
NEWEST = "(SELECT id FROM confirmations ORDER BY created_at DESC LIMIT 1)"


async def test_postgres_opens_no_order_without_a_confirmation(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    """As if every check in our Python were gone."""
    shopper = Shopper(client, await test_user(client, budget=None))
    me = await who(shopper)
    big = next(d for d in dishes("Pune", plain) if d.price > 250)

    async def by_hand(*steps: str, dish: str = CHEAP.id) -> None:
        async with user_scope(engine, me.id) as session:
            for step in steps:
                given = {"me": me.id, "by": me.name, "dish": dish}
                await session.execute(
                    text(step), {k: v for k, v in given.items() if f":{k}" in step}
                )

    def order(confirmation: str = NEWEST, total: object = CHEAP.price) -> str:
        return ORDER.format(confirmation=confirmation, total=total)

    def item(quantity: int = 1, price: object = "price") -> str:
        return ITEM.format(quantity=quantity, price=price)

    async def fails(why: str, *steps: str, dish: str = CHEAP.id) -> None:
        with pytest.raises(DBAPIError, match=why):
            await by_hand(*steps, dish=dish)
        assert await shopper.orders() == []

    await shopper.put(CHEAP)
    await fails("no valid confirmation|null value", order("NULL"), item())
    await fails("no valid confirmation", order(f"'{uuid.uuid4()}'"), item())
    await shopper.bill()
    await fails("no valid confirmation", order(total=1), item(price=1))
    await fails("do not add up", order())
    await fails("do not add up", order(), item(quantity=2))
    await fails("another price", order(), item(price=1))
    meat = dishes("Pune", lambda d: d.veg_type == "nonveg")[0]
    await fails("not safe", order(), item(), dish=meat.id)
    forbidden = "permission denied"
    await fails(forbidden, "UPDATE confirmations SET used_at = NULL")
    await fails(forbidden, "UPDATE confirmations SET expires_at = now() + interval '9 minutes'")
    await run(engine, "UPDATE confirmations SET expires_at = now() WHERE user_id = :me", me=me.id)
    await fails("no valid confirmation", order(), item())

    # ₹2,000: the database wants to see that someone was asked a second time.
    await shopper.put(big, 10, instead_of=CHEAP.id)
    await shopper.bill()
    large = order(total=big.price * 10), item(quantity=10)
    await fails("no valid confirmation", *large, dish=big.id)

    await shopper.put(CHEAP, instead_of=big.id)
    await shopper.bill()
    await by_hand(order(), item())
    assert len(await shopper.orders()) == 1
    for attack in (
        "DELETE FROM orders",
        "UPDATE order_items SET price = 1",
        "DELETE FROM order_items",
        "UPDATE orders SET placed_at = now()",
        "UPDATE orders SET user_id = user_id",
        "UPDATE order_payments SET amount = 1",
        "INSERT INTO order_payments (order_id, user_id, amount, reason, by) "
        "SELECT id, user_id, -500, 'cancel', 'me' FROM orders",
    ):
        with pytest.raises(DBAPIError, match=forbidden):
            await by_hand(attack)


async def test_nobody_sees_the_order_of_someone_else(
    client: httpx.AsyncClient, ravi: Shopper
) -> None:
    await ravi.put(CHEAP)
    order = (await ravi.place((await ravi.bill())["confirmation_id"])).json()
    stranger = bearer(await test_user(client))
    assert (await client.get("/api/orders", headers=stranger)).json() == []
    hidden = await client.get(f"/api/orders/{order['id']}", headers=stranger)
    missing = await client.get("/api/orders/TW22222222", headers=stranger)
    assert (hidden.status_code, hidden.json()) == (missing.status_code, missing.json())
    assert hidden.status_code == 404


async def test_an_order_keeps_its_prices_and_names(ravi: Shopper, engine: AsyncEngine) -> None:
    await ravi.put(CHEAP)
    order = (await ravi.place((await ravi.bill())["confirmation_id"])).json()
    try:
        await run(engine, "UPDATE dishes SET price = 9, name = 'Gone' WHERE id = :id", id=CHEAP.id)
        assert [steady(o) for o in await ravi.orders()] == [steady(order)]
    finally:
        undo = "UPDATE dishes SET price = :price, name = :name WHERE id = :id"
        await run(engine, undo, price=CHEAP.price, name=CHEAP.name, id=CHEAP.id)


async def test_a_deleted_person_takes_the_orders_along(ravi: Shopper, engine: AsyncEngine) -> None:
    await ravi.put(CHEAP)
    await ravi.place((await ravi.bill())["confirmation_id"])
    me = await who(ravi)
    await run(engine, "DELETE FROM users WHERE id = :me", me=me.id)
    async with session_scope(engine) as session:
        for table in ("confirmations", "orders", "order_items", "carts"):
            left = await session.scalar(
                text(f"SELECT count(*) FROM {table} WHERE user_id = :me"),  # noqa: S608
                {"me": me.id},
            )
            assert left == 0, table
    assert (await ravi.client.get("/api/cart", headers=ravi.headers)).status_code == 401
