"""pnpm check:live <address>: is the website on the internet ready for a stranger and for a test?

It does what the contest does: asks for a test token, connects to /mcp and orders. The test people
and their simulated orders stay in the database; nobody is charged anything.
"""

import asyncio
import json
import re
import secrets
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
CLAUDE = "https://claude.ai/oauth/mcp-oauth-client-metadata"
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


async def check_sign_in_for_apps(site: str, web: httpx.AsyncClient, report: Report) -> None:
    """Goes the way that Claude goes, up to the page where the person presses "Allow"."""
    refused = await web.post("/mcp", json={})
    where = re.search(r'resource_metadata="([^"]+)"', refused.headers.get("www-authenticate", ""))
    report.add(refused.status_code == 401 and where, "/mcp asks strangers to sign in")
    if not where:
        return
    server = (await web.get(where[1])).json()
    signs = (await web.get(f"{site}/.well-known/oauth-authorization-server")).json()
    right = server["resource"] == f"{site}/mcp" and server["authorization_servers"] == [site]
    report.add(right and signs["issuer"] == site, "AI apps find out where to sign in")
    question = {
        "client_id": CLAUDE,
        "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
        "response_type": "code",
        "scope": "order_food offline_access",
        "state": secrets.token_urlsafe(16),
        "code_challenge": secrets.token_urlsafe(32),
        "code_challenge_method": "S256",
        "resource": f"{site}/mcp",
    }
    # Whatever a browser or an extension sends, the person must land on the page, not see text.
    for headers in ({}, {"Sec-Fetch-Mode": "cors", "Accept": "application/json"}):
        page = await web.get(signs["authorization_endpoint"], params=question, headers=headers)
        where_to = page.headers.get("location", "")
        asks = page.status_code == 302 and "/connect?" in where_to and "sig=" in where_to
        report.add(asks, "Claude may ask for permission" + (", in any browser" if headers else ""))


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
        hello = (await web.get("/api/hello?city=Bengaluru&diet=veg")).json()
        sky, now = hello.get("weather"), hello.get("now") or {"dish": {}}
        about = f"{sky['sky']}, feels like {sky['feels_like']}°" if sky else "no answer"
        shops = (await web.get("/api/restaurants?city=Bengaluru&diet=veg")).json()
        menu = (await web.get(f"/api/menu/{shops[0]['id']}?city=Bengaluru&diet=nonveg")).json()
        dishes = sum(len(f["choices"]) for f in menu["foods"])
        report.add(dishes == 25, f"{len(shops)} restaurants, {dishes} dishes at {menu['name']}")
        report.add(sky, f"The weather in Bengaluru: {about}")
        report.add(now["dish"].get("name"), f"Genie offers {now['dish'].get('name')}")
        await check_sign_in_for_apps(site, web, report)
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
