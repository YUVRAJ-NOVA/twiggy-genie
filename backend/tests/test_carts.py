"""An unsafe dish must never enter a cart, and a cart must notice when a dish becomes unsafe."""

import asyncio
import itertools
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from people import bearer, make_pass, sign_up, test_user
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.dataset import Allergen, Dish, load_dataset
from twiggy.db import session_scope, user_scope
from twiggy.main import app
from twiggy.safety import Diet, is_safe
from twiggy.settings import get_settings
from twiggy.tables import RestaurantRow

pytestmark = pytest.mark.anyio

DATA = load_dataset(get_settings().data_dir)
RESTAURANTS = {r.id: r for r in DATA.restaurants}
PRAWN_LOVER = {"diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai"}
EVERY_SET = [
    frozenset(c) for n in range(len(Allergen) + 1) for c in itertools.combinations(Allergen, n)
]


def dishes(city: str, fits: Callable[[Dish], bool] = lambda d: True) -> list[Dish]:
    """Dishes of open restaurants in this city."""
    here = [d for d in DATA.dishes if RESTAURANTS[d.restaurant_id].city == city]
    return [d for d in here if RESTAURANTS[d.restaurant_id].is_open and fits(d)]


def two_from_one(city: str, fits: Callable[[Dish], bool]) -> tuple[Dish, Dish]:
    """Two different dishes of one restaurant."""
    for one, two in itertools.combinations(dishes(city, fits), 2):
        if one.restaurant_id == two.restaurant_id and one.name != two.name:
            return one, two
    raise AssertionError


def plain(d: Dish) -> bool:
    return is_safe(d, Diet.VEG, set(Allergen) - {Allergen.DAIRY})


class Shopper:
    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self.client = client
        self.headers = bearer(token)

    async def put(self, dish: Dish | str, quantity: int = 1, **more: Any) -> httpx.Response:
        dish_id = dish if isinstance(dish, str) else dish.id
        return await self.client.put(
            f"/api/cart/dishes/{dish_id}",
            headers=self.headers,
            json={"quantity": quantity, **more},
        )

    async def cart(self) -> dict[str, Any]:
        answer = await self.client.get("/api/cart", headers=self.headers)
        assert answer.status_code == 200, answer.text
        cart: dict[str, Any] = answer.json()
        return cart


@pytest.fixture
async def ravi(client: httpx.AsyncClient) -> Shopper:
    """Vegetarian, no allergies, Pune, budget 500."""
    return Shopper(client, await test_user(client))


@pytest.fixture
async def asha(client: httpx.AsyncClient, engine: AsyncEngine) -> Shopper:
    """The same, but signed in on the website, so the profile can change."""
    shopper = Shopper(client, make_pass(await sign_up(engine)))
    start = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}
    assert (await client.patch("/api/me", headers=shopper.headers, json=start)).status_code == 200
    return shopper


# ---------- nothing unsafe gets in ----------


async def test_python_and_postgres_agree_on_every_dish(engine: AsyncEngine) -> None:
    """Every dish with every diet and every set of allergens: 1.5 million answers."""
    async with session_scope(engine) as session:
        for diet in Diet:
            answers = await session.execute(
                text("""
                    SELECT want.n, array_agg(d.id) FILTER (WHERE is_safe(
                        d.veg_type, d.jain_friendly, d.allergens, :diet,
                        string_to_array(want.avoid, ',')
                    ))
                    FROM dishes d, unnest(CAST(:avoid AS text[])) WITH ORDINALITY want(avoid, n)
                    GROUP BY want.n ORDER BY want.n
                """),
                {"diet": diet.value, "avoid": [",".join(sorted(s)) for s in EVERY_SET]},
            )
            for (_, safe), avoid in zip(answers, EVERY_SET, strict=True):
                assert set(safe or ()) == {d.id for d in DATA.dishes if is_safe(d, diet, avoid)}


@pytest.mark.parametrize("diet", list(Diet))
async def test_every_dish_is_tried_against_every_allergy(
    client: httpx.AsyncClient, engine: AsyncEngine, diet: Diet
) -> None:
    """Pushes every dish straight into the table, as if our Python check did not exist."""
    token = await test_user(client, diet=diet)
    me = await app.state.keeper.let_in(token)
    for allergen in [None, *Allergen]:
        avoid = {allergen} if allergen else set()
        async with session_scope(engine) as session:
            await session.execute(
                text("UPDATE users SET allergens = :a WHERE id = :me"),
                {"a": sorted(avoid), "me": me.id},
            )
            await session.execute(
                text("INSERT INTO carts (user_id) VALUES (:me) ON CONFLICT DO NOTHING"),
                {"me": me.id},
            )
        async with session_scope(engine) as session:
            # asyncpg cannot fill in values inside a DO block, but this id is our own.
            await session.execute(text("CREATE TEMP TABLE got_in (id text) ON COMMIT DROP"))
            await session.execute(
                text(f"""
                    DO $$ DECLARE r record; d record; BEGIN
                      FOR r IN SELECT id FROM restaurants LOOP
                        DELETE FROM cart_items WHERE user_id = '{me.id}';
                        UPDATE carts SET restaurant_id = r.id WHERE user_id = '{me.id}';
                        FOR d IN SELECT id FROM dishes WHERE restaurant_id = r.id LOOP
                          BEGIN
                            INSERT INTO cart_items
                              (user_id, dish_id, restaurant_id, quantity, added_by)
                              VALUES ('{me.id}', d.id, r.id, 1, 'attacker');
                            INSERT INTO got_in VALUES (d.id);
                          EXCEPTION WHEN check_violation THEN NULL;
                          END;
                        END LOOP;
                      END LOOP;
                    END $$
                """)  # noqa: S608
            )
            got_in = set(await session.scalars(text("SELECT id FROM got_in")))
        assert got_in == {d.id for d in dishes("Pune") if is_safe(d, diet, avoid)}


@pytest.mark.parametrize(
    ("profile", "unsafe", "reason"),
    [
        ({"allergens": ["peanut"]}, lambda d: "peanut" in d.allergens, "allergen"),
        ({"diet": "jain"}, lambda d: not d.jain_friendly and d.veg_type == "veg", "diet"),
        ({"diet": "veg"}, lambda d: d.veg_type == "egg", "diet"),
        ({"diet": "eggetarian"}, lambda d: d.veg_type == "nonveg", "diet"),
        (PRAWN_LOVER, lambda d: "Prawn" in d.name, "allergen"),
    ],
)
async def test_a_refusal_says_why_and_offers_something_safe(
    client: httpx.AsyncClient, profile: dict[str, Any], unsafe: Callable[[Dish], bool], reason: str
) -> None:
    shopper = Shopper(client, await test_user(client, **profile))
    dish = dishes(profile.get("city", "Pune"), unsafe)[0]
    answer = await shopper.put(dish)
    assert answer.status_code == 409
    refusal = answer.json()
    assert refusal["reason"] == reason
    assert dish.name in refusal["detail"]
    assert refusal["instead"]
    for offer in refusal["instead"]:
        offered = next(d for d in DATA.dishes if d.id == offer["id"])
        avoid = {Allergen(a) for a in profile.get("allergens", ())}
        assert is_safe(offered, Diet(profile.get("diet", "veg")), avoid)
    assert all(line["dish_id"] != dish.id for line in (await shopper.cart())["lines"])


async def test_closed_far_and_unknown(client: httpx.AsyncClient, ravi: Shopper) -> None:
    closed = next(d for d in DATA.dishes if plain(d) and not RESTAURANTS[d.restaurant_id].is_open)
    neighbour = await test_user(client, city=RESTAURANTS[closed.restaurant_id].city)
    refusal = (await Shopper(client, neighbour).put(closed)).json()
    assert refusal["reason"] == "closed"
    assert closed.restaurant_id not in str(refusal["instead"])
    far = await ravi.put(dishes("Mumbai", plain)[0])
    assert far.json()["reason"] == "other_city"
    assert (await ravi.put("D9999")).status_code == 404
    for nonsense in ("biryani", "D0001%00", "D0001' OR 1=1", "../me"):
        assert (await ravi.put(nonsense)).status_code in (404, 422), nonsense
    assert (await ravi.cart())["version"] == 0, "a refused change leaves no trace"


async def test_someone_who_never_answered_about_allergies(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    new = Shopper(client, make_pass(await sign_up(engine)))
    assert (await new.cart())["lines"] == []
    answer = await new.put(dishes("Pune", plain)[0])
    assert answer.json()["reason"] == "ask_allergies_first"


# ---------- the numbers ----------


async def test_the_total_and_the_time(ravi: Shopper) -> None:
    one, two = two_from_one("Pune", plain)
    await ravi.put(one, 2)
    cart = (await ravi.put(two)).json()
    assert cart["total"] == one.price * 2 + two.price
    assert cart["count"] == 3
    assert cart["minutes"] == max(line["minutes"] for line in cart["lines"])
    assert cart["over_budget_by"] == max(0, cart["total"] - 500)
    assert cart["can_order"]
    names = {one.id, two.id}
    assert all(m["price"] <= max(0, 500 - cart["total"]) for m in cart["more"])
    assert not names & {m["id"] for m in cart["more"]}


async def test_sending_the_same_request_twice_adds_it_once(ravi: Shopper) -> None:
    dish = dishes("Pune", plain)[0]
    await ravi.put(dish, 2)
    assert (await ravi.put(dish, 2)).json()["count"] == 2
    assert (await ravi.put(dish, 0)).json()["restaurant"] is None
    assert (await ravi.put(dish, 0)).status_code == 200


@pytest.mark.parametrize("quantity", [-1, 101, 1.5, "many", None])
async def test_strange_amounts(ravi: Shopper, quantity: Any) -> None:
    assert (await ravi.put(dishes("Pune", plain)[0], quantity)).status_code == 422


async def test_ten_for_the_office_is_fine_but_fifty_one_is_not(ravi: Shopper) -> None:
    dish = dishes("Pune", plain)[0]
    assert (await ravi.put(dish, 10)).json()["over_budget_by"] > 0
    assert (await ravi.put(dish, 51)).json()["reason"] == "too_many"
    assert (await ravi.cart())["count"] == 10


# ---------- one restaurant, swaps ----------


async def test_another_restaurant_needs_a_yes(ravi: Shopper) -> None:
    here = dishes("Pune", plain)
    one = here[0]
    other = next(d for d in here if d.restaurant_id != one.restaurant_id)
    await ravi.put(one)
    refusal = (await ravi.put(other)).json()
    assert refusal["reason"] == "other_restaurant"
    assert refusal["restaurant"]["id"] == one.restaurant_id
    assert (await ravi.put(other, leaving=other.restaurant_id)).status_code == 409
    assert (await ravi.cart())["restaurant"]["id"] == one.restaurant_id
    cart = (await ravi.put(other, leaving=one.restaurant_id)).json()
    assert [line["dish_id"] for line in cart["lines"]] == [other.id]


async def test_a_swap_is_one_step(ravi: Shopper) -> None:
    one, two = two_from_one("Pune", plain)
    await ravi.put(one, 2)
    cart = (await ravi.put(two, 2, instead_of=one.id)).json()
    assert [(line["dish_id"], line["quantity"]) for line in cart["lines"]] == [(two.id, 2)]
    # Swapping the only dish for one from elsewhere drops nothing else, so nothing is asked.
    other = next(d for d in dishes("Pune", plain) if d.restaurant_id != one.restaurant_id)
    assert (await ravi.put(other, instead_of=two.id)).status_code == 200


async def test_a_refused_swap_keeps_the_old_dish(ravi: Shopper) -> None:
    one = dishes("Pune", plain)[0]
    before = (await ravi.put(one)).json()
    meat = dishes("Pune", lambda d: d.veg_type == "nonveg")[0]
    assert (await ravi.put(meat, instead_of=one.id)).status_code == 409
    assert await ravi.cart() == before


# ---------- the world changes while the cart waits ----------


async def test_a_new_allergy_blocks_what_is_already_in_the_cart(asha: Shopper) -> None:
    milky, fine = two_from_one("Pune", lambda d: d.veg_type == "veg" and d.allergens <= {"dairy"})
    if "dairy" not in milky.allergens:
        milky, fine = next(
            (a, b)
            for a in dishes("Pune", lambda d: d.veg_type == "veg" and "dairy" in d.allergens)
            for b in dishes("Pune", plain)
            if a.restaurant_id == b.restaurant_id and "dairy" not in b.allergens
        )
    await asha.put(fine)
    await asha.put(milky)
    await asha.client.patch("/api/me", headers=asha.headers, json={"allergens": ["dairy"]})
    cart = await asha.cart()
    blocked = next(line for line in cart["lines"] if line["dish_id"] == milky.id)
    assert [p["reason"] for p in blocked["problems"]] == ["allergen"]
    assert not cart["can_order"]
    assert cart["total"] == fine.price
    assert (await asha.put(milky, 2)).status_code == 409, "not one more of it"
    assert all("dairy" not in i["allergens"] for i in blocked["instead"] + cart["more"])
    # One tap repairs it, and taking it out always works.
    assert (await asha.put(milky, 0)).json()["can_order"]


async def test_moving_or_closing_blocks_the_order(asha: Shopper, engine: AsyncEngine) -> None:
    dish = dishes("Pune", plain)[0]
    await asha.put(dish)

    async def close(is_open: bool) -> None:
        async with session_scope(engine) as session:
            await session.execute(
                update(RestaurantRow)
                .where(RestaurantRow.id == dish.restaurant_id)
                .values(is_open=is_open)
            )

    await close(False)
    try:
        cart = await asha.cart()
        assert cart["lines"][0]["problems"][0]["reason"] == "closed"
        assert not cart["can_order"]
    finally:
        await close(True)
    move = {"city": "Mumbai", "leaving": {"city": "Pune"}}
    await asha.client.patch("/api/me", headers=asha.headers, json=move)
    assert (await asha.cart())["lines"][0]["problems"][0]["reason"] == "other_city"


async def test_extra_care_for_one_order_only(ravi: Shopper) -> None:
    milky = dishes("Pune", lambda d: d.veg_type == "veg" and "dairy" in d.allergens)[0]
    await ravi.put(milky)

    async def care(**rules: Any) -> dict[str, Any]:
        answer = await ravi.client.patch("/api/cart", headers=ravi.headers, json=rules)
        extra: dict[str, Any] = answer.json()["only_this_order"]
        return extra

    assert await care(avoid=["dairy"]) == {"diet": None, "avoid": ["dairy"]}
    assert not (await ravi.cart())["can_order"]
    assert (await ravi.put(milky)).json()["reason"] == "allergen"
    # A looser wish is ignored, and an empty one forgets nothing.
    assert await care(diet="nonveg", avoid=[]) == {"diet": None, "avoid": ["dairy"]}
    assert (await care(diet="jain"))["diet"] == "jain"
    assert (await care(diet="veg"))["diet"] == "jain"
    await ravi.client.delete("/api/cart", headers=ravi.headers)
    assert (await ravi.put(milky)).status_code == 200
    me = (await ravi.client.get("/api/me", headers=ravi.headers)).json()
    assert me["allergens"] == [], "the profile was never touched"


# ---------- people ----------


async def test_nobody_sees_or_changes_another_cart(
    client: httpx.AsyncClient, engine: AsyncEngine, ravi: Shopper
) -> None:
    dish = dishes("Pune", plain)[0]
    await ravi.put(dish)
    stranger = Shopper(client, await test_user(client))
    assert (await stranger.cart())["lines"] == []
    await client.delete("/api/cart", headers=stranger.headers)
    assert (await ravi.cart())["count"] == 1
    token = stranger.headers["Authorization"].removeprefix("Bearer ")
    attacker = await app.state.keeper.let_in(token)
    victim = await app.state.keeper.let_in(ravi.headers["Authorization"].removeprefix("Bearer "))
    async with user_scope(engine, attacker.id) as session:
        for attack in ("DELETE FROM cart_items", "UPDATE cart_items SET quantity = 99"):
            assert (await session.execute(text(attack))).rowcount == 0  # type: ignore[attr-defined]
    for attack in (
        "INSERT INTO carts (user_id) VALUES (:victim)",
        "UPDATE carts SET user_id = :victim",
        "INSERT INTO cart_items (user_id, dish_id, restaurant_id, quantity, added_by) "
        "SELECT CAST(:victim AS uuid), id, restaurant_id, 9, 'x' FROM dishes LIMIT 1",
        "SELECT description FROM restaurants",
        "ALTER TABLE cart_items DISABLE TRIGGER guard_cart",
    ):
        with pytest.raises(DBAPIError, match=r"permission denied|row-level|must be owner|not safe"):
            async with user_scope(engine, attacker.id) as session:
                given = {"victim": victim.id} if ":victim" in attack else {}
                await session.execute(text(attack), given)
    assert (await ravi.cart())["count"] == 1


async def test_the_cart_shows_which_assistant_added_a_dish(asha: Shopper) -> None:
    new = await asha.client.post("/api/tokens", headers=asha.headers, json={"name": "Claude"})
    claude = Shopper(asha.client, new.json()["token"])
    one, two = two_from_one("Pune", plain)
    await asha.put(one)
    await claude.put(two)
    assert [line["added_by"] for line in (await asha.cart())["lines"]] == ["website", "Claude"]


async def test_two_devices_at_once_lose_nothing(ravi: Shopper) -> None:
    one = dishes("Pune", plain)[0]
    same = [d for d in dishes("Pune", plain) if d.restaurant_id == one.restaurant_id][:4]
    answers = await asyncio.gather(*(ravi.put(d) for d in same))
    assert {a.status_code for a in answers} == {200}
    cart = await ravi.cart()
    assert cart["count"] == len(same)
    assert cart["version"] == len(same)


async def test_deleting_a_person_deletes_the_cart(ravi: Shopper, engine: AsyncEngine) -> None:
    await ravi.put(dishes("Pune", plain)[0])
    me = await app.state.keeper.let_in(ravi.headers["Authorization"].removeprefix("Bearer "))
    async with session_scope(engine) as session:
        await session.execute(text("DELETE FROM users WHERE id = :me"), {"me": me.id})
        left = await session.scalar(
            text("SELECT count(*) FROM cart_items WHERE user_id = :me"), {"me": me.id}
        )
    assert left == 0
