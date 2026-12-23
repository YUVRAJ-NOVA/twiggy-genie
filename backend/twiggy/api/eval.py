"""The contest's tests start here. The path and the answer are fixed by the brief."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request
from limits import parse
from limits.aio.strategies import MovingWindowRateLimiter
from pydantic import BaseModel, ValidationError

from twiggy.accounts import TestProfile, create_test_user
from twiggy.api.deps import Engine, OpenCounter

router = APIRouter(prefix="/api/eval", tags=["contest"])

# Enough for any test run, and it stops someone from filling the database.
AT_MOST = parse("120/minute")


class TestToken(BaseModel):
    __test__ = False

    token: str


@router.post("/token")
async def test_token(
    request: Request,
    engine: Engine,
    counter: OpenCounter,
    body: Annotated[
        dict[str, Any],
        Body(
            examples=[{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}]
        ),
    ],
) -> TestToken:
    """Creates a fresh user with this profile. The token works as the MCP bearer token."""
    limiter: MovingWindowRateLimiter = request.app.state.limiter
    caller = request.client.host if request.client else "unknown"
    if not await limiter.hit(AT_MOST, "eval", caller):
        raise HTTPException(429, "Too many test users. Wait a minute.", {"Retry-After": "60"})
    try:
        profile = TestProfile.read(body, counter.words, counter.menu.cities)
    except ValidationError as problem:
        fields = ", ".join(str(e["loc"][0]) for e in problem.errors() if e["loc"])
        raise HTTPException(422, f"Check these fields: {fields}") from None
    except ValueError as problem:
        raise HTTPException(422, str(problem)) from None
    return TestToken(token=await create_test_user(engine, profile))
