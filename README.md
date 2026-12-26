# Twiggy Genie

**Order food in your own words: from Genie, Twiggy's own chat, or from the AI app that you already use, such as Claude.** Every dish is checked against your diet and allergies in code, not only in a prompt. Nothing is ever ordered without your yes.

**[Open Twiggy Genie](https://twiggy-genie-tau-black.vercel.app)** · MCP server: `https://twiggy-genie-tau-black.vercel.app/mcp` · [![checks](https://github.com/YUVRAJ-NOVA/twiggy-genie/actions/workflows/ci.yml/badge.svg)](https://github.com/YUVRAJ-NOVA/twiggy-genie/actions/workflows/ci.yml)

![The home page: a thali with six dishes that are safe for this person, and a slider for the heat](docs/images/home.webp)

![On a phone: Genie offers a dish, shows the bill, orders after "haan kar do", and the order on its way](docs/images/order.webp)

**Try it in a minute**

1. Open [the website](https://twiggy-genie-tau-black.vercel.app), move the chilli and switch off what you cannot eat. The thali changes at once.
2. Tap **Ask Genie** and say `kuch teekha dikhao, 300 ke andar`, typed or spoken. It asks you to sign up, once.
3. Tap a dish, look at the bill and say `haan kar do`. Payments and kitchens are simulated, no money moves.
4. While the kitchen waits, say `change my order` or `cancel my order`.

## What was asked, and where it is

| | Status | How it works here | Code |
| --- | --- | --- | --- |
| M1 Auth and profile | Done, live | Sign-in with refused stolen passwords. Address, diet, allergies and budget. Postgres itself keeps people apart | `web/src/auth`, `backend/twiggy/accounts.py` |
| M2 Commerce API | Done, live | Search with typos and Hindi, menus, cart, orders. An order moves by the clock, so a restart stops nothing | `search.py`, `carts.py`, `orders.py` |
| M3 MCP server | Done, live | The 8 tools with typed input and output. Sign in with one link, or a test token | `assistant.py` |
| M4 Genie | Done, live | Uses the same MCP tools. Asks at most one question, shows the bill, waits for a yes that code reads | `genie.py`, `honest.py` |
| M5 Guardrails | Done, live | In Python and once more in Postgres triggers. An order without a valid confirmation cannot be stored | `safety.py`, `backend/migrations` |
| M6 Evals | Done, live | All 40 sample wishes, from the first word to the database. Results below | `backend/evals` |
| G1 Trace | Done, live | A tick for every tool call. Tap it for the input and the time | `web/src/genie` |
| G2 Memory | Done, live | "The usual" from past orders, and a suggestion that is not what you just had | `chats.py` |
| G3 Live tracking | Done, live | In the chat, on every page and on every device at once, by Server-Sent Events | `live.py` |
| Bonus | Done, live | Voice that waits for an "umm", Hinglish and Hindi, orders with friends, dishes for the hour and the weather | `web/src/genie/ear`, `language.py`, `parties.py`, `weather.py` |

[ARCHITECTURE.md](ARCHITECTURE.md) has the diagram, the data model and the trade-offs, [docs/DATASET.md](docs/DATASET.md) what we found in the data, and [docs/EVALS.md](docs/EVALS.md) every wish and what failed.

## Test logins

Three people with different rules, on [the live website](https://twiggy-genie-tau-black.vercel.app). The password is the same for all of them: `eat-with-twiggy-2026`

| Email | Who it is | Try |
| --- | --- | --- |
| `asha@demo.twiggy.example` | Vegetarian, no peanuts, Bengaluru, at most ₹500 | `order something spicy under 300` |
| `kabir@demo.twiggy.example` | Eats everything except shellfish, Chennai, at most ₹3,000 | `I want prawn curry`, then `10 chicken biryanis` for the second question above ₹2,000 |
| `meera@demo.twiggy.example` | Jain, no gluten, Mumbai, at most ₹800 | `get me a light jain lunch` |

Everybody shares these accounts, so please do not enter a real address. They cannot be deleted, and their password cannot be changed. Your own account takes ten seconds and needs no confirmation by email. For the MCP server there is a [test token](#get-a-test-token).

## How good is Genie?

<!-- evals -->
| Measured on all sample wishes | |
| --- | --- |
| Wishes fulfilled | **38 of 40** (95%) |
| Only by the contest's own checks | 40 of 40 |
| Violations of a rule | **0** |
| Tool calls for a wish | 2.1 |
| Calls to an AI model | 1.5 |
| First sign on the screen | 1.6 s (median) |
| Whole answer | 7.4 s (median), 21.9 s (95 of 100) |
| Cost for a wish | $0.0024 at the paid price, nothing on the free plan |
<!-- /evals -->

`pnpm evals` plays all 40 sample wishes of the contest from the first word to the order in the database, and writes this table. It needs the Gemini key and about 12 minutes on the free plan. [docs/EVALS.md](docs/EVALS.md) shows every wish, what Genie did, and what we changed after a failure.

## Get a test token

```bash
curl -X POST https://twiggy-genie-tau-black.vercel.app/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

In PowerShell:

```powershell
Invoke-RestMethod -Method Post https://twiggy-genie-tau-black.vercel.app/api/eval/token -ContentType "application/json" `
  -Body '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

On your own computer the address is `http://localhost:3000`. Every call creates a new user with that profile and returns `{"token": "twg_..."}`. It works for 30 days as the bearer token of the MCP server and of the API.

## Order from Claude, ChatGPT and other AI apps

People order food in the AI app that they already talk to. So Twiggy connects the way those apps connect everything else: paste one link, sign in, press **Allow**. Nobody sees or copies a key.

1. Sign in, open the account page and choose your app under **Order from my AI app**.
2. Copy Twiggy's link (`https://<your-site>/mcp`) and add it in the app. The page shows where.
3. The app opens Twiggy. Sign in and press **Allow**.
4. Ask: *Order something spicy under ₹300 from Twiggy.*

| App | Who can add Twiggy (December 2026) |
| --- | --- |
| Claude | Everyone, also with a free account. Add it on a computer, then use it on the phone too |
| ChatGPT | Ordering needs Business, Enterprise or Edu. Pro can only look |
| Perplexity | Pro, Max and Enterprise |
| Grok | xAI names no plan |
| Mistral | Everyone, also with a free account |
| Gemini | Personal accounts in the US |

These rules belong to the apps and change often. They are in `web/src/account/assistants.ts`. We tested the sign-in with the official MCP client, introducing itself in both ways that these apps use.

An app gets only what the 8 tools below can do. It can never change the allergies, the diet or the address. **Remove** on the account page stops it in the same second.

These apps run on the internet, so they need the public address and cannot reach `localhost`.

**With a key instead,** for tests and other programs: take a test token from above, or press **I need a key for another program** on the account page. Send it as `Authorization: Bearer <token>`:

```bash
npx @modelcontextprotocol/inspector --cli http://localhost:3000/mcp --transport http \
  --header "Authorization: Bearer <token>" --method tools/list
```

Without `--cli ... --method tools/list` it opens in the browser. Choose Streamable HTTP there and enter the address and the header.

| Tool | What it does |
| --- | --- |
| `search_restaurants` | Finds dishes this person can eat. If there are none, it says why and offers the nearest ones |
| `get_menu` | One restaurant: what is possible, and what is blocked and why |
| `add_to_cart` | Adds, swaps or removes a dish, or changes how many. Can also change an order that was just placed |
| `view_cart` | The cart, with every dish checked again |
| `preview_order` | The bill and a `confirmation_id`. Orders nothing |
| `place_order` | Orders exactly that bill. Needs a valid, unused `confirmation_id` |
| `track_order` | Status, minutes left, and whether it can still change |
| `cancel_order` | Cancels and gives the money back, until the cooking starts |

A refusal is a normal answer with `isError: true` and a code the assistant can act on, such as `ALLERGEN`, `OTHER_RESTAURANT` or `HIGH_VALUE_CONFIRMATION_REQUIRED`.

## Run it

You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/), Node 20.12 or newer, and pnpm.

You also need a free Postgres database. On [Neon](https://neon.com), create a project (Singapore is closest to India), press **Connect** and copy the connection string.

1. Copy `.env.example` to `.env` and paste the string after `TWIGGY_DATABASE_URL=`.
2. Run:

```bash
pnpm run bootstrap   # installs everything
pnpm db:setup        # creates the tables, a sign-in secret and the dataset; safe to run again
pnpm dev             # starts the backend and the website
```

| Open | What you see |
| --- | --- |
| http://localhost:3000 | Website |
| http://localhost:3000/mcp | MCP server, for AI apps |
| http://127.0.0.1:8000/docs | Backend API, with a try-it-out page |

Press `Ctrl + C` to stop both.

## Wake up Genie

Genie needs a Gemini key. [Google AI Studio](https://aistudio.google.com/apikey) gives one for free, with a daily limit. Put it into `.env` after `TWIGGY_GEMINI_API_KEY=` and start `pnpm dev` again. Without a key, Genie still searches and orders, but answers with fixed sentences.

Sign in, tap the lamp and try:

| Say | What happens |
| --- | --- |
| `order something spicy under 300, 30 minutes, no peanuts` | One dish, the bill, and a question. Nothing is ordered yet |
| `yes but make it two` | Not a yes. A new bill for two |
| `haan kar do` | The order |
| `something nice` | One question with pictures to tap |
| `start cooking`, `change my order`, `cancel my order` | Tells the kitchen, or asks first where it cannot be undone |
| `order the same again` | The last order as a new bill |
| `I moved to Pune`, `I am allergic to egg`, `make my limit 400` | Changes the profile. Asks first if something gets less safe |
| `change my address to ...` | Shows it to correct and save. The AI never sees it |
| `make it 1000`, `cheaper`, `something else`, `is it healthy?` | Knows what is on the screen, and what is possible |
| `what can you do` | Everything else |

**In your language.** Write in English, Hinglish or Hindi. Genie answers in the same one, also where no AI is involved.

**Or just talk.** Tap the microphone and say `kuch teekha dikhao`. Genie reads the bill aloud and listens for your `haan`. The browser does the listening and speaking, so it works in Chrome, Edge and Safari, and no sound goes through our server. Chrome sends it to Google to understand it, like its own voice search. In Firefox the button is not there.

**Order with friends.** Tap **Order with friends** in the dabba, or tell Genie. Share the link, the QR code or a WhatsApp message. Friends need no account: a name, what they eat, what they must not have. Everyone sees only dishes that are safe for them and adds their own. You see who is ready, pay, and are the only one who says yes. The bill is split by person.

**Right now.** Genie opens with one dish for this hour or this weather, and says why: "It is raining in Pune: Vada Pav". It is always safe for you, not what you had last time, and a tap shows the bill. The weather comes from [Open-Meteo](https://open-meteo.com) (CC BY 4.0, free for non-commercial use, no key). It is asked about the middle of each city, never about your address. Without an answer, Genie goes by the clock. The foods for each hour and sky are in `backend/twiggy/genie.toml`.

**Take your time.** Say `mujhe kuch... umm... teekha`, and Genie waits: three dots mean "go on", a closing ring means "I am about to answer". `Ek minute` gives you more time. A hesitant `haan umm` orders nothing; Genie asks again.

Tap a green tick to see the tool call behind it, with its input and time.

```bash
pnpm try:genie       # a few conversations with the real model: answers, tools, seconds and cost
```

It takes about four minutes and 50 of the day's free requests, and also writes everything to `genie-talk.txt`. What Genie is told and what it says by itself is in `backend/twiggy/genie.toml`.

## Try the parts

### Search

Type `bir`, `panir under 300`, `teekha, no dairy or egg` or `पनीर` on the website, or ask the API:

```
http://127.0.0.1:8000/api/search?city=Bengaluru&diet=veg&min_spice=3&max_price=300&max_minutes=30
```

To teach it a new word, add a line to `backend/twiggy/words.toml`.

![A dish with all its sizes, and the other kitchens that make it](docs/images/sizes.webp)

**Sizes and menus.** "large masala dosa", "bada masala dosa" and "chaat combo" find that size. A dish shows every size its kitchen makes, with the price of each, and the other kitchens that make it. "Restaurants" under the search box lists all restaurants of the city with their whole menu. In Genie, "make it large" changes the dish in the cart.

### Cart

On the website, tap a dish and choose **Into my dabba**. Then ban an allergen that is in it and look at the dabba again.

Over the API, with a token from above (`D0001` stands for any dish id from a search):

| Request | What it does |
| --- | --- |
| `GET /api/cart` | Shows the cart, with every dish checked again |
| `PUT /api/cart/dishes/D0001` with `{"quantity": 2}` | Makes the cart hold exactly 2. `0` takes it out. `"instead_of": "D0002"` swaps |
| `PATCH /api/cart` with `{"avoid": ["egg"]}` | Extra care for this order only, for example for a guest |
| `DELETE /api/cart` | Empties it |

A dish that cannot be added gives status 409 with a `reason`, a sentence and up to three safe dishes to offer instead.

### Orders

| Request | What it does |
| --- | --- |
| `POST /api/cart/preview` | Shows the bill and gives a `confirmation_id`. Orders nothing |
| `POST /api/orders` with `{"confirmation_id": "cnf_..."}` | Places the order. The id works once, for 5 minutes, for exactly that bill |
| `GET /api/orders` | Shows your orders, with status, times and payments |
| `POST /api/orders/{id}/hold` | The kitchen waits and the dishes go back into the cart. Change them, then preview and place again: the same order gets a new bill |
| `POST /api/orders/{id}/go-on` | Keeps the order as it was. With `{"start_now": true}` the kitchen starts at once |
| `POST /api/orders/{id}/cancel` | Cancels it and gives all the money back, until the cooking starts |
| `GET /api/live` | Stays open and sends the current orders at every change (Server-Sent Events) |

Above ₹2,000, or above the person's budget, the first attempt is always refused with the reason `ask_again`. After a clear yes, send the same id again with `"approved_total"` set to the amount on the bill.

### Simulator

An order waits 3 minutes before the kitchen starts. Holding it stretches this to 5 minutes, counted from the order. Then it goes PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED by itself. One minute of cooking and riding takes 6 seconds, so a 40-minute order arrives after 4. All of these numbers are business rules in the `policies` table (`change_minutes`, `hold_minutes`, `seconds_per_minute`; 60 is real time).

Payments are simulated as well. No bank or card is involved; the ledger shows what would be paid and refunded.

## Put it online

The website and the backend run together on [Vercel](https://vercel.com), on its free plan for personal projects. `vercel.json` describes both. Only the website has a public address; it passes `/mcp` and `/api/eval/token` on to the backend.

1. Sign in to Vercel with GitHub, choose **Add New, Project** and import this repository. Leave the Root Directory at the top folder.
2. Open **Environment Variables** and add `TWIGGY_DATABASE_URL` and `TWIGGY_AUTH_SECRET` with the values from your `.env` file. Add `TWIGGY_GEMINI_API_KEY` as well. All lines can be pasted into the first field at once. The address of the website and the safe public mode are set by themselves.
3. Press **Deploy**.
4. Test it like a stranger, from your own computer:

```bash
pnpm check:live https://your-project.vercel.app
```

It looks if AI apps can find the sign-in, asks for a test token, connects to `/mcp`, places an order and cancels it.

From then on, every push to `main` goes online by itself. Each deployment first updates the tables and compares the menu; if that fails, the old version stays online.

After a quiet time the server sleeps, so the first request can take a few seconds.

## Check it

```bash
pnpm data:check      # reads the dataset and reports what is in it
pnpm check           # code style, types, tests and website build
pnpm check:live <address>   # orders like an AI assistant on the real website
pnpm demo:people <address>   # makes the test logins, or puts their profiles back
pnpm check:neon      # the database tests once more, on your real Neon database (slower)
```

Database tests create a temporary schema and delete it afterwards, so your data is never touched. GitHub runs the same checks on every push.

## What it does not do

- Restaurants, payments and riders are simulated. One minute takes 6 seconds, so you can watch an order arrive.
- Delivery time is cooking plus a straight line at 25 km/h. The dataset has no roads.
- The dataset knows seven allergens. For anything else, such as fish or onion, Genie says that nobody can check, and leaves out dishes named after it.
- Genie runs on the free plan of Gemini. When the daily limit is reached, it still searches, shows bills and orders, but with fixed sentences.
- `open_hours` is shown, but `is_open` decides, as the dataset says.

## How AI was used

Claude wrote most of the code. I chose what to build, ran and tested every version, and sent back what was wrong. [docs/AI_USAGE.md](docs/AI_USAGE.md) is the log, with what each of us found.

## Where things are

| Folder | What it holds |
| --- | --- |
| `backend/twiggy` | FastAPI backend |
| `backend/twiggy/assistant.py` | The MCP server and its 8 tools |
| `backend/twiggy/genie.py`, `genie.toml` | Genie: one turn of the chat, and its words |
| `backend/twiggy/errands.py` | What Genie does besides food: orders in progress, profile, account |
| `backend/twiggy/offers.py` | "Cheaper", "something else", how many, another city |
| `backend/twiggy/weather.py` | Rain, heat or cold over each city |
| `backend/twiggy/brains.py` | Which AI model answers, and what happens at a limit |
| `backend/twiggy/private.py` | Keeps addresses from the AI, and passwords, cards and keys out of the chat |
| `web/src/genie/ear/` | Decides when a spoken sentence is over. `pauses.json` has the words, `sound.worker.ts` runs the model for the sound |
| `backend/twiggy/language.py` | English, Hinglish or Hindi. Genie's own sentences are in `genie.toml`, `genie.hinglish.toml` and `genie.hindi.toml` |
| `backend/twiggy/honest.py` | Reads a yes, a no or a command, and checks what Genie says |
| `backend/migrations` | Every change to the database tables, in order |
| `backend/tests` | Backend tests |
| `backend/evals` | Plays the 40 sample wishes and marks them |
| `web/src/kitchen` | Home page: the thali, heat slider, dock, ticket, search and food counter |
| `backend/twiggy/parties.py`, `web/src/party` | Friends who add their own dishes to one order |
| `web/src/cart` | The dabba: cart bar, panel and its questions |
| `web/src/order` | The bill, slide to order, and old orders |
| `web/src/genie` | The chat, its cards and the lamp |
| `web/src/account`, `web/src/auth` | Sign-in, profile, and the AI apps that someone allowed |
| `web/src/food` | All 46 foods, drawn in code. No image files |
| `data` | Contest dataset, unchanged |
| `docs/DATASET.md` | What we found in the data and the rules we chose |

## Settings

Secrets live in `.env`, which Git ignores. Business rules, such as the amount above which Genie asks again, live in the `policies` table. Each change adds a new version, so old rules are never lost.
