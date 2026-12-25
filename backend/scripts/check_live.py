"""pnpm check:live <address>: is the website on the internet ready for a stranger and for a test?

It does what the contest does: asks for a test token, connects to /mcp and orders. The test people
and their simulated orders stay in the database; nobody is charged anything.
"""

import asyncio
import json
import sys
import time
from typing import Any

import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

TOOLS = {
    *("search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order"),
    *("place_order", "track_order", "cancel_order"),
}
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


class Report:
    def __init__(self) -> None:
        self.failed = 0
        self._since = time.perf_counter()

    def add(self, good: object, what: str) -> None:
        now = time.perf_counter()
        print(f"  {'ok  ' if good else 'FAIL'}  {now - self._since:5.1f} s  {what}")
        self._since = now
        self.failed += not good


async def check(site: str, report: Report) -> None:
    async with httpx.AsyncClient(base_url=site, timeout=60) as web:
        page = await web.get("/")
        report.add(page.status_code == 200 and "Twiggy Genie" in page.text, "The website opens")
        safe = "strict-transport-security" in page.headers and "'unsafe-eval'" not in str(
            page.headers.get("content-security-policy")
        )
        report.add(safe or site.startswith("http://"), "It runs in its safe, public mode")
        status = await web.get("/api/status")
        dishes = status.json().get("dishes") if status.status_code == 200 else status.status_code
        report.add(dishes == 3000, f"The backend and the database answer: {dishes} dishes")
        session = await web.get("/api/auth/get-session")
        report.add(session.status_code == 200, "Sign-in is ready")
        report.add((await web.get("/api/me")).status_code == 401, "A stranger sees no profile")
        report.add((await web.post("/mcp", json={})).status_code == 401, "/mcp needs a key")
        answer = await web.post("/api/eval/token", json=PROFILE)
        report.add(answer.status_code == 200, "A test token without signing in")
        headers = {"Authorization": f"Bearer {answer.json()['token']}"}

    async with (
        httpx.AsyncClient(headers=headers, timeout=60) as http,
        Client(streamable_http_client(f"{site}/mcp", http_client=http)) as client,
    ):

        async def ask(tool: str, **arguments: Any) -> dict[str, Any]:
            result = await client.call_tool(tool, arguments)
            text = getattr(result.content[0], "text", "{}")
            found: dict[str, Any] = json.loads(text)
            return found

        names = {tool.name for tool in (await client.list_tools()).tools}
        report.add(names == TOOLS, "An assistant connects and sees the 8 tools")
        found = await ask("search_restaurants", query="paneer", max_price=400)
        dish = found["restaurants"][0]["dishes"][0]
        report.add(dish["price"] <= 400, f"Search: {dish['name']} for ₹{dish['price']}")
        cart = await ask("add_to_cart", dish_id=dish["dish_id"])
        report.add(cart["total"] == dish["price"], "Into the cart")
        invented = await ask("place_order", confirmation_id="cnf_invented")
        report.add(invented.get("error") == "UNKNOWN_CONFIRMATION", "An invented id is refused")
        bill = await ask("preview_order")
        order = await ask("place_order", confirmation_id=bill["confirmation_id"])
        report.add(order.get("status") == "PLACED", f"Ordered: {order.get('order_id')}")
        gone = await ask("cancel_order", order_id=order["order_id"])
        report.add(gone.get("refunded") == order["total"], "Cancelled, all money back")


def main() -> int:
    if len(sys.argv) != 2:
        print("Give the address of the website: pnpm check:live https://twiggy-genie.vercel.app")
        return 1
    site = sys.argv[1].rstrip("/")
    site = site if "://" in site else f"https://{site}"
    # Windows may use an old code page, which has no rupee sign.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(f"Checking {site}")
    report = Report()
    try:
        asyncio.run(check(site, report))
    except Exception as problem:
        while isinstance(problem, ExceptionGroup):
            problem = problem.exceptions[0]
        report.add(False, f"Stopped here: {type(problem).__name__}: {problem}"[:300])
    print("Everything works." if not report.failed else "Send this list to Claude.")
    return bool(report.failed)


if __name__ == "__main__":
    sys.exit(main())
