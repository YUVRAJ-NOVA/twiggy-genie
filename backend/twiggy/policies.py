"""Business rules, read from the newest row of the policies table."""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.tables import PolicyRow

Weight = Annotated[float, Field(ge=0, le=1)]


class Ranking(BaseModel):
    """How much each thing counts when safe dishes are put in order."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    dish_rating: Weight = 0.45
    restaurant_rating: Weight = 0.2
    speed: Weight = 0.2
    price: Weight = 0.15


class Policies(BaseModel):
    """The defaults here are only the first version that gets saved."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    travel_speed_kmh: Annotated[float, Field(gt=0, le=100)] = 25
    spicy_from: Annotated[int, Field(ge=1, le=5)] = 3
    ask_again_above: Annotated[int, Field(gt=0)] = 2000
    confirmation_minutes: Annotated[int, Field(gt=0, le=60)] = 5
    ranking: Ranking = Ranking()
    furthest_home_km: Annotated[float, Field(gt=0, le=200)] = 40
    test_user_days: Annotated[int, Field(gt=0, le=365)] = 30
    tokens_per_user: Annotated[int, Field(gt=0, le=100)] = 10
    most_of_one_dish: Annotated[int, Field(gt=0, le=100)] = 50
    # An order can be changed or cancelled for this long. Then the kitchen starts.
    change_minutes: Annotated[int, Field(gt=0, le=30)] = 3
    # Someone who holds the order gets this long, counted from the moment it was placed.
    hold_minutes: Annotated[int, Field(gt=0, le=30)] = 5
    # How long one minute of cooking and riding takes in the simulator. 60 is real time.
    seconds_per_minute: Annotated[int, Field(gt=0, le=60)] = 6

    @model_validator(mode="after")
    def holding_never_shortens(self) -> Self:
        if self.hold_minutes < self.change_minutes:
            raise ValueError("hold_minutes must not be shorter than change_minutes")
        return self


class PoliciesMissing(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The database is empty. Run: pnpm db:setup")


async def current_policies(session: AsyncSession) -> Policies:
    row = await session.scalar(select(PolicyRow).order_by(PolicyRow.version.desc()).limit(1))
    if row is None:
        # Without rules nothing may be sold. Never fall back to guesses.
        raise PoliciesMissing
    return Policies.model_validate(row.rules)


async def save_policies(session: AsyncSession, policies: Policies) -> int:
    newest = await session.scalar(select(PolicyRow.version).order_by(PolicyRow.version.desc()))
    version = (newest or 0) + 1
    session.add(PolicyRow(version=version, rules=policies.model_dump()))
    await session.flush()
    return version
