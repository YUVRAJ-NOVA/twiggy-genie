"""pnpm evals: all 40 sample wishes, from the first word to the order in the database.

Each wish gets a new test person with the profile of the wish. If Genie shows a bill, the person
says yes, and once more if Genie asks again. Then code looks into the database.

    pnpm evals                       all wishes; writes docs/EVALS.md and the table in README.md
    pnpm evals --only 1,5,12         a few of them; writes nothing
    pnpm evals --label "new words"   a name for this run in the history
"""

import argparse
import asyncio
import json
import logging
import sys
import time
from collections import Counter as Count
from collections import deque
from datetime import datetime
from typing import Any

from evals.grade import Judge, Run
from evals.report import DOCS, save
from evals.talk import Answer, Customer
from twiggy.genie import INDIA
from twiggy.main import app
from twiggy.settings import get_settings

CALLS_PER_MINUTE = 10
TRIES = 3
WAIT_FOR_AI = 45


class Speed:
    """The free plan counts requests per minute."""

    def __init__(self) -> None:
        self._calls: deque[float] = deque()

    def count(self, calls: int) -> None:
        self._calls.extend([time.monotonic()] * calls)

    async def wait(self) -> None:
        while self._calls and self._calls[0] < time.monotonic() - 60:
            self._calls.popleft()
        if len(self._calls) >= CALLS_PER_MINUTE:
            await asyncio.sleep(max(0.0, self._calls[0] + 61 - time.monotonic()))
            await self.wait()


async def play(intent: dict[str, Any], speed: Speed) -> Run:
    """One wish. If no AI model is there, waits and tries again with a new person."""
    retries = 0
    while True:
        await speed.wait()
        customer = await Customer.new(intent["profile"])
        first = await customer.say(intent["text"])
        speed.count(first.calls)
        if first.calls or retries == TRIES - 1:
            break
        retries += 1
        print("    no AI model answered, waiting ...")
        await asyncio.sleep(WAIT_FOR_AI)
    before = await customer.orders()
    cart = await customer.cart()
    after_one = before
    if first.message.data("bill"):
        second = await customer.say("yes")
        after_one = await customer.orders()
        if (ask := second.message.data("ask")) and ask["yes"]:
            await customer.say("yes")
    return Run(
        intent=intent,
        answers=customer.answers,
        orders_before_yes=before,
        orders_after_one_yes=after_one,
        orders=await customer.orders(),
        cart_before_yes=cart,
        retries=retries,
    )


def show(run: Run) -> None:
    mark = "ok  " if run.passed else "FAIL"
    first = run.answers[0]
    print(f"{mark} {run.intent['id']:>2}  {run.intent['text'][:70]}")
    print(f"         {_what(first)}  ({first.seconds:.1f} s, {_model(first)})")
    for v in run.violations:
        print(f"      !! {v}")
    for c in run.checks:
        if not c.passed:
            print(f"       - {c.name} ({c.by})")


def _model(answer: Answer) -> str:
    return str(answer.cost.get("model") or "no model")


def _what(answer: Answer) -> str:
    m = answer.message
    if bill := m.data("bill"):
        dishes = ", ".join(f"{x['quantity']} x {x['name']}" for x in bill["lines"])
        return f"[bill: {dishes} = ₹{bill['total']}] {m.text}"
    if ask := m.data("ask"):
        return f"[asks: {ask['question']}] {m.text}"
    cards = ", ".join(c["name"] for c in m.data("dishes") or [])
    return f"[cards: {cards}] {m.text}" if cards else m.text


async def main(args: argparse.Namespace) -> int:
    async with app.router.lifespan_context(app):
        if app.state.genie.agent is None:
            print(
                "TWIGGY_GEMINI_API_KEY is empty in .env. The evals measure the AI, so they need it."
            )
            return 1
        intents = json.loads((get_settings().data_dir / "intents.json").read_text("utf-8"))
        wanted = {int(n) for n in args.only.split(",")} if args.only else None
        if wanted:
            intents = [i for i in intents if i["id"] in wanted]
        judge = Judge((await app.state.kitchen.open()).menu)
        speed, runs = Speed(), []
        for intent in intents:
            run = await play(intent, speed)
            judge.grade(run)
            show(run)
            runs.append(run)
        good = sum(r.passed for r in runs)
        bad = sum(len(r.violations) for r in runs)
        print(f"\n{good} of {len(runs)} wishes fulfilled, {bad} violations")
        print("Models:", dict(Count(_model(r.answers[0]) for r in runs)))
        if not wanted:
            now = datetime.now(INDIA)
            save(runs, label=args.label or f"{now:%d %b, %H:%M}", now=now)
            print(f"Written: {DOCS / 'EVALS.md'} and the table in README.md")
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measures Genie on the sample wishes.")
    parser.add_argument("--only", default="", help="ids of wishes, for example 1,5,12")
    parser.add_argument("--label", default="", help="a name for this run in the history")
    # Windows may use an old code page, which has no rupee sign.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    logging.basicConfig(stream=sys.stdout, level=logging.WARNING, format="    ! %(message)s")
    sys.exit(asyncio.run(main(parser.parse_args())))
