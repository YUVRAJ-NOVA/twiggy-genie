"""What the sky does over each city, so that Genie can offer something hot when it rains.

Open-Meteo (open-meteo.com, CC BY 4.0) needs no key. One question covers all cities, and the answer
is kept for a while. Food never waits for the weather: without an answer Genie goes by the clock.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from enum import StrEnum

import httpx2 as httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from twiggy.delivery import Point

log = logging.getLogger(__name__)

LONGEST_WAIT = 1.5
ASK_AGAIN_AFTER = 20 * 60
TRY_AGAIN_AFTER = 5 * 60
TOO_OLD = 2 * 60 * 60
# https://open-meteo.com/en/docs, "WMO Weather interpretation codes": drizzle, rain, showers, storm.
WET = frozenset({*range(51, 68), *range(80, 83), *range(95, 100)})
HOT_FROM = 33
COLD_UP_TO = 18


class Sky(StrEnum):
    RAIN = "rain"
    HOT = "hot"
    COLD = "cold"
    MILD = "mild"


class Weather(BaseModel):
    sky: Sky
    feels_like: int
    """Degrees Celsius."""


class _Current(BaseModel):
    apparent_temperature: float
    weather_code: int


class _Place(BaseModel):
    current: _Current


_ANSWER = TypeAdapter(list[_Place])


def _read(now: _Current) -> Weather:
    degrees = round(now.apparent_temperature)
    if now.weather_code in WET:
        sky = Sky.RAIN
    elif degrees >= HOT_FROM:
        sky = Sky.HOT
    elif degrees <= COLD_UP_TO:
        sky = Sky.COLD
    else:
        sky = Sky.MILD
    return Weather(sky=sky, feels_like=degrees)


class WeatherWatch:
    def __init__(self, url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url = url
        self._transport = transport
        self._lock = asyncio.Lock()
        self._known: dict[str, Weather] = {}
        self._known_at = float("-inf")
        self._ask_at = float("-inf")

    async def over(self, city: str, centres: Mapping[str, Point]) -> Weather | None:
        if not self._url:
            return None
        async with self._lock:
            if time.monotonic() >= self._ask_at:
                await self._ask(centres)
        return self._known.get(city) if time.monotonic() - self._known_at < TOO_OLD else None

    async def _ask(self, centres: Mapping[str, Point]) -> None:
        now = time.monotonic()
        self._ask_at = now + TRY_AGAIN_AFTER
        question = {
            "latitude": ",".join(f"{p.lat:.2f}" for p in centres.values()),
            "longitude": ",".join(f"{p.lng:.2f}" for p in centres.values()),
            "current": "apparent_temperature,weather_code",
        }
        try:
            async with (
                asyncio.timeout(LONGEST_WAIT),
                httpx.AsyncClient(transport=self._transport) as web,
            ):
                answer = await web.get(self._url, params=question)
                answer.raise_for_status()
                places = _ANSWER.validate_python(answer.json())
        except (httpx.HTTPError, TimeoutError, ValidationError, ValueError) as problem:
            log.warning("No weather: %s", type(problem).__name__)
            return
        if len(places) == len(centres):
            self._known = {city: _read(p.current) for city, p in zip(centres, places, strict=True)}
            self._known_at = now
            self._ask_at = now + ASK_AGAIN_AFTER
