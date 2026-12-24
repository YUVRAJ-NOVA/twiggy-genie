"""Someone who fills a cart in the tests."""

import itertools
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
from people import bearer

from twiggy.dataset import Allergen, Dish, load_dataset
from twiggy.safety import Diet, is_safe
from twiggy.settings import get_settings

DATA = load_dataset(get_settings().data_dir)
RESTAURANTS = {r.id: r for r in DATA.restaurants}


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

    async def preview(self) -> httpx.Response:
        return await self.client.post("/api/cart/preview", headers=self.headers)

    async def bill(self) -> dict[str, Any]:
        answer = await self.preview()
        assert answer.status_code == 200, answer.text
        bill: dict[str, Any] = answer.json()
        return bill

    async def place(self, confirmation_id: str, **more: Any) -> httpx.Response:
        return await self.client.post(
            "/api/orders",
            headers=self.headers,
            json={"confirmation_id": confirmation_id, **more},
        )

    async def orders(self) -> list[dict[str, Any]]:
        orders: list[dict[str, Any]] = (
            await self.client.get("/api/orders", headers=self.headers)
        ).json()
        return orders
