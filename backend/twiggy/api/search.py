from typing import Annotated

from fastapi import APIRouter, Query

from twiggy.api.deps import Home, OpenCounter
from twiggy.search import Search, SearchResult

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search")
async def search(counter: OpenCounter, home: Home, ask: Annotated[Search, Query()]) -> SearchResult:
    """Safe dishes from open restaurants. If there are none, says which single limit to change."""
    if home:
        ask = ask.model_copy(update={"lat": home.lat, "lng": home.lng})
    return counter.searcher.search(ask)
