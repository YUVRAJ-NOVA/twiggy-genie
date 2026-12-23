# Twiggy Genie

Order food in your own words, from Genie's web chat or any AI assistant that supports MCP. Every dish is checked against the user's diet and allergies in code, not just in the prompt.

**Status:** under construction. Working today: dataset checks, diet and allergen rules tested on every dish, and the interactive home page. Chat, cart, orders and the MCP server come next.

## Run it

You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/), Node.js 22 or newer, and pnpm.

```bash
pnpm run bootstrap   # installs everything (first time only)
pnpm dev             # starts the backend and the website
```

| Open | What you see |
| --- | --- |
| http://localhost:3000 | Website |
| http://127.0.0.1:8000/docs | Backend API, with a try-it-out page |

Press `Ctrl + C` to stop both.

## Check it

```bash
pnpm data:check      # reads the dataset and reports what is in it
pnpm check           # code style, types, tests and website build
```

GitHub runs the same checks on every push.

## Where things are

| Folder | What it holds |
| --- | --- |
| `backend/twiggy` | FastAPI backend |
| `backend/tests` | Backend tests |
| `web/src/kitchen` | Home page: the thali, heat slider, dock, ticket and food counter |
| `web/src/food` | All 46 foods, drawn in code. No image files |
| `data` | Contest dataset, unchanged |
| `docs/DATASET.md` | What we found in the data and the rules we chose |

## Settings

Copy `.env.example` to `.env`. No values are needed yet. `.env` is ignored by Git; never commit keys.
