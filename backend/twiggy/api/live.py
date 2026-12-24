from collections.abc import AsyncIterable

from fastapi import APIRouter
from fastapi.sse import EventSourceResponse

from twiggy.api.deps import Engine, OpenCounter, SomePerson, TheBell
from twiggy.live import News, news

router = APIRouter(prefix="/api", tags=["orders"])


@router.get("/live", response_class=EventSourceResponse)
async def live(
    engine: Engine, counter: OpenCounter, person: SomePerson, bell: TheBell
) -> AsyncIterable[News]:
    """Stays open and sends the current orders whenever they, or the cart, change."""
    async for item in news(engine, counter, person, bell):
        yield item
