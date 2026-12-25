"""Chooses the AI model for a message.

A small, fast model answers most of them. Someone who is upset, corrects Genie or asks for many
things at once gets a larger model that thinks longer. On the free plan every model has its own
limits, so the next one takes over when one has had enough, and that one gets a rest.
"""

import logging
import re
import time
from collections.abc import Sequence

from pydantic_ai import ModelSettings
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from twiggy.settings import Settings
from twiggy.understand import Words

log = logging.getLogger(__name__)

A_MINUTE, A_WHILE, AN_HOUR = 60, 180, 3600
MANY_WORDS = 14


class Brains:
    def __init__(self, quick: Sequence[Model], careful: Sequence[Model]) -> None:
        self.quick, self.careful = tuple(quick), tuple(careful)
        self._resting: dict[str, float] = {}

    def choose(self, *, careful: bool) -> Model:
        """The other group follows as a reserve."""
        # Only one careful model gets a try. Waiting for three of them is worse than a quick answer.
        careful_ones = self._awake(self.careful)
        quick_ones = self._awake(self.quick)
        order = careful_ones[:1] + quick_ones if careful else quick_ones + careful_ones[:1]
        models = order or [*self.quick, *self.careful][:1]
        if len(models) == 1:
            return models[0]
        return FallbackModel(*models, fallback_on=self._take_over)

    def someone_is_awake(self) -> bool:
        return bool(self._awake([*self.quick, *self.careful]))

    def _awake(self, models: Sequence[Model]) -> list[Model]:
        now = time.monotonic()
        return [m for m in models if self._resting.get(m.model_name, 0) <= now]

    def _take_over(self, problem: Exception) -> bool:
        self.give_a_rest(problem)
        return isinstance(problem, ModelAPIError)

    def give_a_rest(self, problem: BaseException) -> None:
        """The next message does not wait for a model that is over its limit, busy or too slow."""
        if not isinstance(problem, ModelAPIError):
            return
        rest = A_WHILE  # Too slow, or no connection.
        if isinstance(problem, ModelHTTPError):
            if problem.status_code in (400, 401, 403):
                return  # Our mistake, such as a wrong key. Waiting does not help.
            if problem.status_code in (404, 429):
                whole_day = problem.status_code == 404 or "PerDay" in str(problem.body)
                rest = AN_HOUR if whole_day else A_MINUTE
        self._resting[problem.model_name] = time.monotonic() + rest
        log.info("%s rests for %s seconds: %s", problem.model_name, rest, str(problem)[:120])


def google_brains(settings: Settings) -> Brains | None:
    if settings.gemini_api_key is None:
        return None
    google = GoogleProvider(api_key=settings.gemini_api_key)

    def models(names: str, **how: object) -> list[Model]:
        return [
            GoogleModel(name.strip(), provider=google, settings=ModelSettings(**how))  # type: ignore[typeddict-item]
            for name in names.split(",")
            if name.strip()
        ]

    return Brains(
        models(settings.genie_models, thinking="low", timeout=8),
        models(settings.genie_careful_models, thinking="low", timeout=10),
    )


def needs_care(said: str, words: Words, answers_before: Sequence[str]) -> bool:
    """Signs that a quick answer may go wrong."""
    plain = " ".join(re.findall(r"[^\W_]+", said.casefold()))
    tokens = plain.split()
    return (
        bool(words.upset.intersection(tokens))
        or any(re.search(rf"\b{re.escape(c)}\b", plain) for c in words.correcting)
        or len(tokens) >= MANY_WORDS
        or (len(answers_before) >= 2 and answers_before[-1] == answers_before[-2] != "")
    )
