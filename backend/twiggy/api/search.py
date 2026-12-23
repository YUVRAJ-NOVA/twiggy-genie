from typing import Annotated

from fastapi import APIRouter, Query

from twiggy.api.deps import OpenCounter, known_city
from twiggy.search import Search, SearchResult

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search")
async def search(counter: OpenCounter, ask: Annotated[Search, Query()]) -> SearchResult:
    """Safe dishes from open restaurants. If there are none, says which single limit to change."""
    known_city(counter, ask.city)
    return counter.searcher.search(ask)
