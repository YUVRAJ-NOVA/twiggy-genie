"""pnpm demo:people <address>: makes the test logins that the README names, or puts them back.

It uses the website like anyone else: signs up, or signs in if the person exists, and saves the
profile. The password is public on purpose. These accounts hold nothing real, and the website does
not let anyone change their password or delete them (web/src/auth/shared.ts).
"""

import asyncio
import sys
from typing import Any

import httpx2 as httpx

PASSWORD = "eat-with-twiggy-2026"  # noqa: S105
# The website takes changes only from its own pages.
LIKE_THE_PAGE = {"Sec-Fetch-Site": "same-origin"}
PEOPLE: list[dict[str, Any]] = [
    {
        "name": "Asha",
        "about": "Vegetarian, no peanuts, at most ₹500",
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    },
    {
        "name": "Kabir",
        "about": "Eats everything except shellfish",
        "profile": {
            **{"diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai", "budget": 3000}
        },
    },
    {
        "name": "Meera",
        "about": "Jain, no gluten",
        "profile": {"diet": "jain", "allergens": ["gluten"], "city": "Mumbai", "budget": 800},
    },
]


def email(person: dict[str, Any]) -> str:
    return f"{person['name'].lower()}@demo.twiggy.example"


async def set_up(site: str, person: dict[str, Any]) -> None:
    who = {"email": email(person), "password": PASSWORD}
    page = LIKE_THE_PAGE | {"Origin": site}
    async with httpx.AsyncClient(base_url=site, headers=page, timeout=40) as web:
        answer = await web.post("/api/auth/sign-in/email", json=who)
        if answer.status_code != 200:
            answer = await web.post("/api/auth/sign-up/email", json=who | {"name": person["name"]})
        if answer.status_code != 200:
            raise SystemExit(f"  FAIL  {email(person)}: {answer.status_code} {answer.text[:200]}")
        now, wanted = (await web.get("/api/me")).json(), person["profile"]
        # Someone may have changed the profile. Going back can mean to allow something again.
        extra = sorted({*(now["allergens"] or [])} - {*wanted["allergens"]})
        leaving = {
            **({"allergens": extra} if extra else {}),
            **({"diet": now["diet"]} if now["diet"] and now["diet"] != wanted["diet"] else {}),
            **({"city": now["city"]} if now["city"] and now["city"] != wanted["city"] else {}),
        }
        saved = await web.patch("/api/me", json=wanted | ({"leaving": leaving} if leaving else {}))
        if saved.status_code != 200:
            raise SystemExit(f"  FAIL  {email(person)}: {saved.status_code} {saved.text[:200]}")
        profile = saved.json()
        good = all(profile[k] == v for k, v in wanted.items())
        print(f"  {'ok  ' if good else 'FAIL'}  {email(person)}: {person['about']}")


async def main(site: str) -> None:
    print(f"Test logins for {site}")
    for person in PEOPLE:
        await set_up(site, person)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Use it like this: pnpm demo:people https://your-project.vercel.app")
    asyncio.run(main(sys.argv[1].rstrip("/")))
