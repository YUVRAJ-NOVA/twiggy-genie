"""Things every endpoint needs."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from twiggy.kitchen import Counter, Kitchen


async def get_counter(request: Request) -> Counter:
    kitchen: Kitchen = request.app.state.kitchen
    return await kitchen.open()


OpenCounter = Annotated[Counter, Depends(get_counter)]


def known_city(counter: OpenCounter, city: str) -> str:
    cities = counter.menu.cities
    if city not in cities:
        raise HTTPException(404, f"Twiggy is not in this city yet. Try: {', '.join(cities)}")
    return city


City = Annotated[str, Depends(known_city)]
