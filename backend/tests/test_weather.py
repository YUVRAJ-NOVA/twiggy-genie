"""Something hot when it rains, something cool in the heat, and always safe for this person."""

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx2 as httpx
import pytest
from test_genie import Model, Talk
from test_genie import model as model
from test_genie import talk as talk

from twiggy import weather as watching
from twiggy.dataset import Allergen
from twiggy.delivery import Point
from twiggy.genie import INDIA, load_lines
from twiggy.main import app
from twiggy.safety import Diet, Rules, is_safe
from twiggy.weather import Sky, Weather, WeatherWatch

pytestmark = pytest.mark.anyio

CENTRES = {"Pune": Point(18.52, 73.86), "Delhi": Point(28.61, 77.21)}
MORNING = datetime(2026, 12, 26, 9, tzinfo=INDIA)
RAIN = Weather(sky=Sky.RAIN, feels_like=24)
HOT = Weather(sky=Sky.HOT, feels_like=38)


def place(feels_like: float, code: int) -> dict[str, Any]:
    return {"current": {"apparent_temperature": feels_like, "weather_code": code}}


class Sender:
    """Stands in for the weather service."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.asked: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    def watch(self) -> WeatherWatch:
        return WeatherWatch("https://sky.example/v1", httpx.MockTransport(self))


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    now = [1000.0]
    monkeypatch.setattr(watching.time, "monotonic", lambda: now[0])

    def later(seconds: float) -> None:
        now[0] += seconds

    return later


@pytest.mark.parametrize(
    ("feels_like", "code", "sky"),
    [
        *((24, 63, Sky.RAIN), (24, 51, Sky.RAIN), (30, 80, Sky.RAIN), (30, 95, Sky.RAIN)),
        *((38.4, 0, Sky.HOT), (33, 3, Sky.HOT), (12, 0, Sky.COLD), (18, 45, Sky.COLD)),
        *((25, 0, Sky.MILD), (25, 3, Sky.MILD), (25, 45, Sky.MILD)),
        # In the rain nobody wants a cold salad, however hot it is.
        (36, 61, Sky.RAIN),
    ],
)
async def test_it_reads_the_sky(feels_like: float, code: int, sky: Sky) -> None:
    sender = Sender([place(feels_like, code), place(25, 0)])
    found = await sender.watch().over("Pune", CENTRES)
    assert found == Weather(sky=sky, feels_like=round(feels_like))


async def test_one_question_for_all_cities_and_only_their_middle(clock: Any) -> None:
    sender = Sender([place(24, 63), place(14, 0)], [place(25, 0), place(25, 0)])
    watch = sender.watch()
    assert (await watch.over("Pune", CENTRES), await watch.over("Delhi", CENTRES)) == (
        Weather(sky=Sky.RAIN, feels_like=24),
        Weather(sky=Sky.COLD, feels_like=14),
    )
    assert len(sender.asked) == 1
    assert dict(sender.asked[0].url.params) == {
        "latitude": "18.52,28.61",
        "longitude": "73.86,77.21",
        "current": "apparent_temperature,weather_code",
    }
    clock(watching.ASK_AGAIN_AFTER)
    assert (await watch.over("Pune", CENTRES)) == Weather(sky=Sky.MILD, feels_like=25)
    assert len(sender.asked) == 2


@pytest.mark.parametrize(
    "broken",
    [
        httpx.ConnectError("no internet"),
        httpx.Response(429, json={"error": True, "reason": "limit"}),
        httpx.Response(200, text="<html>"),
        {"latitude": 1},
        [{"current": {}}],
        [place(25, 0)],
    ],
    ids=["offline", "limit", "not json", "one place", "empty", "too few"],
)
async def test_without_an_answer_the_old_one_stays_for_a_while(clock: Any, broken: Any) -> None:
    sender = Sender([place(24, 63), place(14, 0)], *[broken] * 100)
    watch = sender.watch()
    assert await watch.over("Pune", CENTRES) == RAIN
    clock(watching.ASK_AGAIN_AFTER)
    assert await watch.over("Pune", CENTRES) == RAIN
    assert await watch.over("Pune", CENTRES) == RAIN
    assert len(sender.asked) == 2, "it does not ask again at once"
    clock(watching.TOO_OLD)
    assert await watch.over("Pune", CENTRES) is None, "old news is no news"


async def test_every_food_in_the_lists_is_on_the_menu(client: httpx.AsyncClient) -> None:
    counter = await app.state.kitchen.open()
    lines = load_lines()
    assert lines.skies.keys() == {Sky.RAIN, Sky.HOT, Sky.COLD}
    for some in [*lines.meals, *lines.skies.values()]:
        assert set(some.foods) <= counter.menu.foods.keys()


@pytest.mark.parametrize("weather", [None, RAIN, HOT, Weather(sky=Sky.COLD, feels_like=9)])
async def test_the_dish_for_right_now_is_always_safe(
    client: httpx.AsyncClient, weather: Weather | None
) -> None:
    counter = await app.state.kitchen.open()
    genie = app.state.genie
    for city in counter.menu.cities:
        for diet in Diet:
            for avoid in [frozenset(), *map(lambda a: frozenset({a}), Allergen)]:
                for hour in (2, 9, 13, 17, 21, 23):
                    rules = Rules(diet=diet, avoid=avoid, city=city)
                    now = MORNING.replace(hour=hour)
                    found = genie.right_now(counter, rules, weather, (), now)
                    if found is None:
                        continue
                    item = counter.menu.by_id[found.dish.id]
                    assert is_safe(item.dish, diet, avoid)
                    assert item.restaurant.city == city
                    assert item.restaurant.is_open
                    assert "{" not in found.why
                    if found.sky:
                        assert item.food in genie.lines.skies[found.sky].foods


async def test_the_reason_is_true(client: httpx.AsyncClient) -> None:
    counter = await app.state.kitchen.open()
    genie = app.state.genie
    rules = Rules(diet=Diet.VEG, avoid=frozenset(), city="Pune")
    rain = genie.right_now(counter, rules, RAIN, (), MORNING)
    assert (rain.why, rain.sky) == ("It is raining in Pune", Sky.RAIN)
    hot = genie.right_now(counter, rules, HOT, (), MORNING)
    assert (hot.why, hot.sky) == ("Feels like 38° in Pune", Sky.HOT)
    for unknown in (None, Weather(sky=Sky.MILD, feels_like=25)):
        plain = genie.right_now(counter, rules, unknown, (), MORNING)
        assert (plain.why, plain.sky) == ("Good for breakfast", None)
    # Not what they had last time, as long as there is something else.
    other = genie.right_now(counter, rules, RAIN, {rain.dish.food}, MORNING)
    assert other.dish.food != rain.dish.food


async def test_the_page_and_the_model_hear_about_the_rain(talk: Talk, model: Model) -> None:
    sky = json.loads(json.dumps([place(24, 63)] * 6))
    app.state.genie.watch = Sender(sky).watch()
    visitor = (await talk.client.get("/api/hello?city=Pune&diet=veg")).json()
    assert visitor["now"]["sky"] == "rain"
    assert visitor["now"]["why"] == "It is raining in Pune"
    assert visitor["now"]["dish"]["food"] not in [s["food"] for s in visitor["starters"]]

    signed_in = await talk.get("/api/chat")
    dish = signed_in["now"]["dish"]
    model.script = ["Hello!"]
    await talk.say("hi there, how are you")
    assert '"weather": "rain, feels like 24\\u00b0"' in model.asked[0][0] or (
        '"weather": "rain, feels like 24°"' in model.asked[0][0]
    )
    # A tap leads to the bill, never to an order.
    answer = await talk.send(dish_id=dish["id"])
    assert answer["bill"]["lines"][0]["dish_id"] == dish["id"]
    assert (await talk.get("/api/orders")) == []


async def test_without_weather_genie_goes_by_the_clock(talk: Talk, model: Model) -> None:
    hello = (await talk.client.get("/api/hello?city=Pune&diet=veg")).json()
    assert hello["weather"] is None
    assert hello["now"]["sky"] is None
    model.script = ["Hello!"]
    await talk.say("hi there, how are you")
    assert '"weather"' not in model.asked[0][0]
