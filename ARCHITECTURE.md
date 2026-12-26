# Architecture

How Twiggy Genie works, and why it was built this way.

## The parts

```mermaid
flowchart LR
  person([Person in a browser]) --> web
  app([Claude, ChatGPT or another AI app]) -->|/mcp, after sign-in| web
  friend([Friend with a link]) --> web
  subgraph vercel [Vercel, Singapore]
    web[Next.js website<br/>pages, sign-in, one public address]
    subgraph api [FastAPI backend, private]
      mcp[MCP server<br/>8 tools]
      genie[Genie<br/>one turn of the chat]
      rules[Search, cart, bill, orders<br/>safety rules]
    end
  end
  web --> mcp & genie & rules
  genie -->|the same tools| mcp
  mcp --> rules
  rules --> db[(Postgres on Neon<br/>row-level security, triggers)]
  db -.->|NOTIFY: something changed| rules
  genie <-->|message, city, cart| gemini[Gemini]
  genie --> sky[Open-Meteo]
  data[/Contest dataset/] -->|pnpm db:setup| db
```

There is one way to a dish: whoever asks, a page, Genie or Claude, passes the same rules, and Postgres checks them again.

## Data model

```mermaid
erDiagram
  restaurants ||--o{ dishes : "makes"
  users ||--o{ user_places : "one address per city"
  users ||--o{ user_tokens : "keys, only hashes"
  users ||--o{ user_events : "history, never edited"
  users ||--|| carts : "has one"
  carts ||--o{ cart_items : "from one restaurant"
  dishes ||--o{ cart_items : "is"
  users ||--o{ confirmations : "bills shown"
  confirmations ||--o| orders : "opens exactly one"
  users ||--o{ orders : "places"
  orders ||--|{ order_items : "copied, for each revision"
  orders ||--|{ order_payments : "paid and refunded"
  users ||--o{ parties : "hosts"
  parties ||--o{ party_seats : "friends"
  parties ||--o{ party_items : "their dishes"
  users ||--o{ chats : "talks"
  chats ||--o{ chat_messages : ""
```

| Tables | Worth knowing |
| --- | --- |
| `restaurants`, `dishes` | The dataset, checked at every start. The role that works for a customer cannot read `description` |
| `users` | Diet, allergens, city, budget. Empty means "not asked yet", an empty list means "no allergies" |
| `carts`, `cart_items` | Two foreign keys make dishes of two restaurants impossible. `version` grows with every change |
| `confirmations` | Hash of the id and a fingerprint of the bill. Used once, for five minutes |
| `orders`, `order_items` | Names, prices and allergens are copied, so an old order never changes with the menu |
| `order_payments` | Written only by a trigger. The sum is always what the order costs now |
| `policies` | Business rules such as ₹2,000. A change adds a version |
| `auth_*` | Sign-in, sessions and the AI apps that someone allowed. Used only by the sign-in library |

## Trade-offs

| We chose | Instead of | What it costs |
| --- | --- | --- |
| Rules in Python and again in Postgres | One place | Two copies. A test compares them for all 3,000 dishes, every diet and 128 sets of allergens |
| Search by word lists and typo matching | Search by meaning (embeddings) | New words must be added by hand. With 46 foods that is quick, free and always the same |
| A small, free model, and code for what must be right | One large model for everything | More code. In return an order needs one or two calls, and a yes needs none |
| Order status worked out from the time | A worker that moves orders | Cooking time is fixed when the order is placed. A restart loses nothing |
| `NOTIFY` in Postgres for live news | Redis or a message queue | Each open server holds one connection. Enough for this size |
| Two services on one free host | A server that always runs | The first visit after a quiet time takes a few seconds |
| One restaurant for each order | Several at once | Someone who wants two kitchens orders twice |
| Sign-in for AI apps by link | Keys to copy | Far more code for sign-in, but people never touch a secret |

**What we would do next:** real roads instead of a straight line, a photo of each dish next to the drawing, reminders such as "your usual on Friday?", and evals that also play long conversations.

## Who is asking

| Someone comes with | Checked by | May do |
| --- | --- | --- |
| A login cookie on the website | Better Auth. It gives our server a signed pass that lasts 5 minutes; the backend checks the signature | Everything of their own |
| A pass in an AI app, such as Claude, that the person allowed | Better Auth signs it for one hour. The backend checks the signature, and at every call if the person still allows this app | Fill the cart and order, only on the MCP server. No other endpoint accepts it |
| A key (`twg_...`) for tests and other programs | The backend, against a stored hash | Read the profile, fill the cart and order. Never change allergies, diet or keys |

## Genie, one message

```
"something spicy under 300"
   |  code reads limits and allergies from the words
   |  code fetches cart, newest order and a first search at the same time
   v
model ---- add_to_cart(D2114) ----> the same MCP server as for every other assistant
   |                                   checks diet, allergies, budget, city
   v
code makes the bill and shows it. Stop.
   |
"yes" --- read by code, no model ---> place_order with the confirmation id
```

| Genie acts by itself | Genie asks first |
| --- | --- |
| Searching, choosing a dish, filling the cart, showing the bill | Placing an order |
| Anything that can be undone for free | Cancelling, and emptying the cart of another restaurant |
| | Above ₹2,000 or over the budget: a second time, with the reason |
| A new allergy, a stricter diet, a smaller budget, if the message says so | Another city, an allergen that is fine again, a looser diet, a larger budget |
| Holding an order, showing anything | Starting the kitchen, if the model only thinks that this was meant |
| | When the wish says nothing about food: once, never twice in a row |

**The model has no button for ordering.** It gets 5 of the 8 MCP tools, and 5 more for errands in our own app. `place_order` and the confirmation id are missing, so no menu text and no clever message can make it order. Code makes the bill, code reads the yes, and code places the order.

**A yes answers only the last question.** "Yes", "haan kar do" and 👍 count only if the message is nothing else and comes directly after the question. "Yes but make it two" is not a yes. If anything was said in between, a late yes brings back the bill and nothing more. Buttons carry the id of their question, so an old tab cannot answer a new one. Our own test conversation found this: "where is my order", "cancel it", "yes" once placed an order that was still waiting for its answer.

**Genie can do what the website can do.** Name, city, address, diet, allergies, budget, holding and starting an order, ordering the same again, refunds, assistants and their keys, password, signing out, deleting the account. A tool for the model never does such a thing by itself; it hands an errand to `errands.py`. That code compares it with the saved profile and with the words of the message, does what is safe, and asks about the rest. The question remembers what the profile said, so the database refuses a yes that comes after another device changed it. These tools are not on the MCP server: a key for an assistant still cannot change a profile.

**Plain requests need no model.** "Where is my order?", "start cooking" or "change my city" are lists in `words.toml`. If the whole message is on a list, code answers: at once, for free, always the same, and also when the model is down.

**Genie remembers what was on the screen, not only what was said.** With each message the model gets the last eight things that the person saw: bills with their dishes and numbers, cards, orders, changes. Before, it had only the words, so "make it 1000" could mean the budget, and "the thing I asked for" meant nothing.

**Numbers and comparisons are code.** "Make it 1000" after a bill is a quantity. A kitchen cooks at most 50 of one dish, so Genie says that and offers 50. "Cheaper", "faster" and "less spicy" are compared with the dish on the screen, the same food first. "Healthy" searches only foods that are steamed, grilled or cooked with little oil, and `[made]` in `words.toml` tells the model how each of the 46 foods is made. So "is it healthy?" gets a fact.

**A bill does not go away because of a question.** If someone asks "is it healthy?", the same bill comes back below the answer. "Order it" names what should happen, so it counts even a moment later. A lonely "yes" does not.

**In another city the food comes along.** The cart of the old city is emptied, and the same food from a kitchen in the new city becomes a new bill.

**One language in, the same language out.** Code sees if someone writes English, Hinglish or Hindi; short words such as "ok" change nothing. The model is told which one to use. All sentences that come from code exist in all three, and a test fails if one is missing or has other blanks to fill. Hindi letters are turned into English ones before the word lists are used, so "हाँ कर दो" and "haan kar do" are the same yes.

**A spoken yes is an ordinary yes.** The browser turns speech into words, and these go through the same door as typed ones. So voice has no rules of its own: it needs the bill first, and a second yes above ₹2,000. Genie listens only after it has finished speaking, so it cannot hear its own "shall I order?". After two silences the microphone goes off.

**Thinking is not the end of a sentence.** A fixed silence is always wrong for someone: short cuts people off, long feels slow. `web/src/genie/ear` weighs three things instead.

1. *The words.* "300 ke andar aur" goes on, "dikhao" is over. The lists are data, in `pauses.json`.
2. *The sound.* Speech recognition often leaves out "umm", so the words alone cannot show it. [Smart Turn](https://github.com/pipecat-ai/smart-turn), a small open model (8 MB, BSD licence), hears it. It runs in a worker inside the browser, and that sound never leaves the computer.
3. *The person.* Whoever often stops and goes on gets more time. Only this one number is remembered, in their own browser.

Neither signal is good enough alone. On 54 sentences from computer voices the model caught every "umm", but took 8 of 16 finished Hindi sentences for unfinished ones, and 4 of 5 broken-off English ones for finished. Together 53 of 54 come out right: at most 1.9 s of waiting after a finished sentence, at least 2.5 s after an unfinished one. These are computer voices, and we made the word lists with such sentences in mind, so real people will do somewhat worse.

Phones give the microphone to one listener at a time, so there the model stays off and words and pace decide. If the model does not load, the same.

**Friends at one table.** One person pays, but everyone eats. So a dish is checked against the rules of whoever eats it: a vegetarian can pay for a friend's chicken, and a friend's peanut allergy counts although it is not their order. `may_eat()` in Postgres asks that for every plate, when it is chosen and again when it is ordered.

- *A friend needs no account.* The link lets them in, and they get a key that opens this one dabba for a day. It does not work for any other endpoint or for the MCP server, and it sits in a cookie that no script can read.
- *Nobody sees more than they must.* A friend sees names, dishes and how far the food is, never the address, the budget or anyone's allergies. The host sees what friends chose, not what they avoid. One thing can be guessed: "Good for sharing" marks dishes that are safe for everyone, so a missing mark says that somebody cannot have it, but not who or why.
- *Only the host says yes.* Each change by a friend makes the open bill invalid, so nobody pays for a dish that they have not seen.
- *Names are not trusted.* They hold only letters, and an AI never gets them. It reads "for a friend".
- *The link is short-lived.* It works for three hours, for twelve friends, and ends with the order.

**A yes must be clear, and it must come after the question.** On a computer Genie still listens while it prepares an answer, so that "...300 ke andar" is not lost. Such words are marked as early. An early yes, or a yes with an "umm", never orders: the server shows the bill and asks again. A no always counts.

**The reason comes with the dish.** `add_to_cart` has an extra field for Genie's model: one sentence that says why. Before, the model needed a second call only to write that sentence. The sentence passes the same honesty check.

**Upset people get the better model.** A small model is enough for "dosa under 200". Someone who swears, corrects Genie ("no, I said...") or writes a long wish gets a larger one that thinks longer (`brains.py`). Each model has its own free limit. One that has reached it, or was too slow, rests, and the next takes over. Nobody waits longer than 5 to 8 seconds for one model.

**What nobody makes now is not replaced in silence.** If no open kitchen has paneer biryani, code refuses to put kadai paneer into the cart. Genie has to say so and wait.

**Measured, not believed.** `pnpm evals` plays the 40 sample wishes with new test persons, says yes to the bill and looks into the database. The judge is plain code and stricter than the contest: the right dish, the right number, and an honest "we do not have that". See [docs/EVALS.md](docs/EVALS.md).

**An open kitchen is never called closed.** Three Chinese restaurants were open in Bengaluru, all of them cook with soy, and Genie told someone with a soy allergy "there are no Chinese restaurants open right now". Every sentence like that is now compared with the menu. If it is wrong, code puts the real reason in its place.

**Claims are checked.** "I put 50 in your cart", "the kitchen is on it" or "hundreds of restaurants" are dropped unless our code has done or counted it. A sentence that Genie said a moment ago is dropped as well.

**Code tells what was done.** A model once wrote "the kitchen is already on it" while the kitchen was waiting for changes. So sentences about orders, money and the profile come from code, which reads the answer of the database. After such an errand the model is not asked again, which also saves a call.

**What a person said goes into every search, even if the model forgets it.** Code reads "no peanuts" and "under 300" from the message and adds them to each tool call. An allergy stays for the whole chat. A dish above the price that was named is refused.

**Genie points at dishes, it does not describe them.** The model writes `[D2114]` and code puts the name there. A sentence with a dish that no tool returned, or with an amount that no tool returned, is dropped before anyone sees it. The bill, the total and the time are drawn from the tool result, never from the model's text.

**Fewer calls, not a bigger model.** What the model would ask for first is already in its first prompt, so a normal order needs two calls to a small, fast model. A yes, a no and a tap on a dish need none. The answer streams, and each tool shows a tick the moment it is done.

**Genie works without its model.** Each model has its own free limit, so the next one takes over when one is used up. If none answers, the search results still come with a plain sentence, and ordering works as always.

**A suggestion with a true reason.** Genie opens with one dish for this moment. Code chooses it, not the model: the weather counts more than the hour, then a food that was not in the last orders, then the rating. It passes the same safety check as every dish. "It is raining in Pune" appears only if the weather service said so and the dish is on the list for rain; otherwise the clock is the reason. One question to the service covers all six cities and is kept for 20 minutes. It may take 1.5 seconds at most, and if it fails the food does not wait. In a conversation the model gets the same fact, so "decide for me" can use it.

**What goes to Google.** The message, the last few messages, the city, the budget, the cart and dishes. Never the saved name, email, address, diet, list of allergies, keys or a confirmation id. (If a dish is refused, or nothing safe matches a wish, it does learn that one reason, such as "contains egg".) `private.py` reads every message first. One about an address is handled by code alone, and later the model only learns that there was a private message. A password, a card number or a key is removed before the message is even saved. A password is typed only into its own form, which talks to the sign-in library. The model can open that form but never sees it. What someone writes in other words, for example a street without the word "address", can not be recognised and does reach the model.

## Decisions

**Postgres keeps people apart, not only our code.** Row-level security shows a transaction only the rows of its own person. Neon's normal login ignores such rules, so every request first gives up that power by becoming `twiggy_user`, a role that must obey them. Tests run queries without any `WHERE` and still see one person. Removing that one line makes 12 tests fail.

**An unsafe dish cannot enter a cart, even if our Python has a bug.** The caller sends only a dish id and a number. Diet, allergies, city, price and opening are read from the database in the same transaction. Then a Postgres trigger checks the dish once more with its own copy of the rule. One test compares both rules for all 3,000 dishes, 4 diets and 128 sets of allergens. Another pushes every dish straight into the table, past the Python check, for every diet with no allergen and with each single one: only the safe ones get in.

**The cart is checked again on every look.** A dish that was safe yesterday may not be today: a new allergy, a stricter diet, a move, a closed restaurant. Such a dish stays visible with the reason, is left out of the total, blocks the order, and comes with safe dishes to swap it for. It is not removed silently.

**An order can be stricter than the profile, never looser.** "No egg today, my friend is allergic" belongs to one cart. An assistant may add such a rule. Only emptying the cart removes it, and the profile stays in force.

**One cart, one restaurant.** Dishes from two restaurants cannot arrive together. Two foreign keys make a mixed cart impossible. Starting over with another restaurant needs a yes, and the request must name the restaurant it leaves.

**"Hold exactly 2", not "add 2".** If an answer gets lost and the request is sent again, nothing is added twice. The cart row is locked during a change, so a phone and an assistant cannot overwrite each other. Every change raises the cart's version, and versions are never reused, so an old confirmation can never fit a new cart.

**Descriptions cannot reach an assistant.** Eight restaurants hide instructions for AIs in their description. The role that works for a customer has no right to read that column.

**The confirmation id lives in code, not in the prompt.** An AI can forget a rule, misread a chat or be tricked by a menu text. So the model never decides whether an order was confirmed. `preview` stores a random id (only its hash) together with a fingerprint of everything that was shown: dishes, amounts, prices, total, address, diet, allergies and budget. `place` accepts it only if it belongs to this person and this assistant, is at most 5 minutes old, was never used, and the fingerprint is still the same.

**Postgres refuses an order without a confirmation.** A trigger on the `orders` table uses up the confirmation in the same step that opens the order. Two orders at the same moment cannot share one. More triggers check that each dish is safe, that each price is today's price and that the lines add up. A test writes orders by hand, past all our Python, and only the honest one gets in. Nobody who works for a customer can delete an order, and changing one needs a new confirmation.

**Large orders need a second yes, and nobody can skip the question.** Above ₹2,000 or over the budget, the first attempt is refused even if it claims that the person agreed. Only then does the exact amount open the way. For ₹2,000, the trigger checks this as well.

**A lost answer never orders twice.** Sending a used id again returns the order that it opened. The website does this by itself when the connection breaks.

**The simulator is a clock, not a worker.** An order stores when the kitchen starts, how long it cooks and how long the ride takes. Its status follows from the time, so nothing has to run in the background, a restart stops no order, and two servers can never disagree. Moving an order into the past in a test is the same as waiting.

**Changing an order reuses the cart.** Holding an order puts its dishes back into the cart, which then remembers which order it changes. So a change goes through the same safety checks, the same bill and the same confirmation as a new order, and an assistant needs nothing new. The change stays with the restaurant. A confirmation made for a change cannot open a new order, and the other way round.

**Doing nothing is always safe.** If the time runs out while someone is choosing, the kitchen starts with the order as it was, and the half-finished change is dropped. It can never turn into a second order.

**The money follows the order by itself.** A trigger compares what was paid with what the order costs now and writes the difference into a ledger: more to pay, money back, or everything back after a cancellation. Nobody can write into the ledger by hand, and a cancelled order can only be refunded once. Old lines of a changed order stay in the database.

**A new allergy also looks at orders on the way.** If someone adds an allergy after ordering, the order turns red and says which dish is not safe. Holding it leaves that dish out.

**Changes arrive without a refresh, on any number of servers.** Each open page keeps one line to the server (Server-Sent Events). It speaks at every new status, and when another device or an assistant changes a cart, an order, a key or the profile. The assistant may have talked to a different server than the page. So the news comes from Postgres: a trigger sends the person's id with `NOTIFY` once the change is saved, and every server that has a page open listens. No code path can forget to ring. The line closes when the page is out of sight, or untouched for 5 minutes with no order on its way, and the first message of a new line catches up on everything.

**Two services, one address, one region.** Next.js is public, FastAPI is private and can only be reached by the website. Both run on Vercel in Singapore, next to the database, because one look at the cart makes several trips to it. Servers there come and go, so nothing important lives in their memory: orders, confirmations, sign-in limits and news are in Postgres. Two things are per server and only approximate: the copy of the menu, and the limits of 120 calls per minute for a key and 120 test tokens per minute.

**A broken deployment never replaces a working one.** The build updates the tables and compares the menu with the dataset before the new version gets any visitor. If a step fails, the old version stays online. Only `main` is deployed, so a pull request cannot touch the real database.

**The address comes only from the profile.** There is no field to send one with an order, so "deliver to 221B Baker Street" in a menu text leads nowhere. The website asks for an address before the first order. Test users have none; for them it stays empty and delivery times count from the city centre.

**The MCP server has no rules of its own.** Its 8 tools call the same functions as the website: the same search, cart, preview and order code, and behind them the same Postgres triggers. So an assistant has no weaker side door, and a rule that changes, changes for everyone.

**AI apps sign in, they do not get a key.** Whoever orders food talks to Claude or ChatGPT, not to a code editor, and must not copy secrets into settings files. So the website is a sign-in server (OAuth 2.1 with PKCE, by Better Auth) and `/mcp` tells a stranger where to find it. Claude and ChatGPT describe themselves on a page of their own website (Client ID Metadata Documents), which proves their address. Gemini, Perplexity and Mistral register first (Dynamic Client Registration).
- *Any program may register and call itself "Claude".* So the question on the screen is not "Allow Claude?" but "claude.ai wants to order for you", with the address that the answer really goes to. The same address stands in the history and next to every dish that the app adds. Registered apps that nobody allows are deleted after a day.
- *A signed pass normally stays good until it ends.* For someone who presses Remove, an hour is too long. So the backend looks up the consent at every call, in the same single trip that reading a key takes.
- *A pass is made for one place.* It names `/mcp` as its audience, so the backend refuses it at every other endpoint, and an app that tricks its model still cannot reach the profile.
- *The tables of the sign-in library stay closed.* Listing and removing apps goes through two database functions that know only the person who asks.
- *The key stays* for the contest's tests and for programs without a browser.

**Large orders ask the human, not the model.** If the assistant's app can show questions (MCP elicitation), our server puts "₹2,387 is a large order. Order it?" in front of the person, and only their answer counts. Even a tricked model cannot say yes for them. Older apps get the refusal described above, which the model has to bring back to the person.

**Tools never drop an argument silently.** The MCP library ignores names it does not know. A model that sends `allergens: ["dairy"]` instead of `also_avoid` would believe that dairy was left out. So an unknown name stops the call and lists the right ones.

**Refusals are answers, not crashes.** Each has a short code, a sentence for the person and, where possible, safe dishes. Every result also says what may come next, for example "show the bill, then stop and wait". That is help for the model. The locks above do not depend on it.

**The MCP server keeps no sessions.** Everything it must remember is in Postgres. Any server can answer any call, and a restart does not break a conversation. It speaks the newest protocol (2026-07-28) and the older one that most assistants still use.

**One public address.** The website passes `/mcp` on to the backend with only the headers that MCP needs, never a cookie. Any website may call `/mcp` from a browser. That is safe because a browser never adds a key by itself.

**An AI assistant cannot weaken someone's safety.** If a menu text tricks it into trying, the backend answers 403.

**Safer is free; giving something up needs a yes.** Adding an allergy or a stricter diet saves at once. Allowing an allergen again, a looser diet or another city opens a yes/no card, and "No" has the focus. The server enforces this too: the request must name what is given up, for example `{"diet": "nonveg", "leaving": {"diet": "veg"}}`, or it answers 409. So a slip of the finger, a bug or an old browser tab cannot remove an allergy.

**Every city has its own address.** Moving from Hyderabad to Bengaluru never carries the old address along, and coming back finds it again.

**People can see what happened.** Changes to allergies, diet, city and keys go into a history that also names the assistant that made them. The database gives nobody the right to edit or delete a line.

**Locks for code that does not exist yet.** `test_locks.py` looks at every table and every endpoint. A new table without row-level security, an endpoint that answers strangers, or a change that a key could make fails the tests by name.

**"Not asked yet" is not "no allergies".** An empty value and an empty list are stored differently, and the website asks once.

**The eval endpoint refuses allergens the dataset has no label for.** Accepting "sesame" would promise a check that nobody can do.

**Stolen passwords are refused.** At sign-up the website asks haveibeenpwned.com, sending only the first 5 letters of a hash. If that service is down, sign-up still works.

**A person's position is never part of an address.** It travels in a header, because addresses end up in log files.

**The browser never calls the backend directly.** The website's server does, so internal addresses stay private.

**One file decides what is safe.** `backend/twiggy/safety.py` is the only place that says whether a person may be offered a dish. The website never filters dishes itself. When someone bans an allergen, the backend keeps the dishes that are still safe and replaces only the others.

**Unsafe data is stopped twice.** The loader rejects unknown allergens and contradictory labels. Postgres has the same rules as constraints, so a bug or a manual edit cannot store a veg dish that contains egg.

**As few trips to the database as possible.** Every trip costs the full distance. Testing a connection before each use was 6 of the 13 trips for one look at the cart, so now only connections that rested for 20 seconds are tested, and single questions run without a transaction. The website also reuses its proof of login for one minute while someone looks around or fills the cart, which saves three more trips; an order, a key or a profile change always checks the login again. So a login that is ended from another device can still look around for up to a minute, but not order. For a visitor on the website, a look at the cart went from 8 trips to 4. The website shows a change at once and corrects itself if the server says no.

**Tables change only through migrations.** A test compares the migrations with the tables in code and fails if they differ.

**Loading is one transaction.** If anything goes wrong halfway, the old menu stays as it was. After loading, everything is read back and compared with the files.

**Business rules have versions.** The newest row in `policies` applies. If there is none, the backend refuses to start instead of guessing.

**Browsing uses a copy of the menu in memory.** After 30 seconds the next visitor starts a refresh in the background, so nobody who is typing waits for the database. If the database is down, the old copy is used for up to 5 minutes. Carts and orders check the database itself.

**Search is ordinary code, not AI.** The menu has 46 foods, so a word list and typo matching (RapidFuzz) answer in a few milliseconds, cost nothing and give the same answer every time. The AI chooses among the dishes that match; it never decides which ones match.

**Typed words can only make a search safer.** "Jain" or "no egg" adds to the person's own diet and allergies. Nothing typed can remove one.

**A word may be unfinished.** While someone types, "bir" already means biryani. Bad news such as "not found" waits until they stop for 0.7 seconds. AI assistants send finished words, so for them this is off. A test types every dish, cuisine, restaurant and Hindi word letter by letter and fails if any step loses it.

**Spelling is matched by sound.** "Panir", "chikan", "vadapav" and "पनीर" all work, and "no penuts" still removes peanuts. Words that only look similar, such as "beer" and biryani, are listed in `words.toml` and never guessed.

**An empty result explains itself.** Every limit is a separate test, so the search can lift one at a time and say, for example, "raise the price to 184 and you get 3 dishes". It never offers to lift diet, allergies or opening status. Random tests check that this advice is true.

**It does not guess.** "Spice House 7" does not exist, so the search returns similar names. The menu has no data about onion, so "no onion" is reported as something it cannot check.
