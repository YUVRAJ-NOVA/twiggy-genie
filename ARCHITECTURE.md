# Architecture

This file grows with the project and describes only what exists now.

```
Browser      ----> Next.js website (web) -> FastAPI backend (backend) -> Postgres
AI assistant ----> /mcp ------^                                             ^
                                             dataset files (data) -- pnpm db:setup
```

## Who is asking

| Someone comes with | Checked by | May do |
| --- | --- | --- |
| A login cookie on the website | Better Auth. It gives our server a signed pass that lasts 5 minutes; the backend checks the signature | Everything of their own |
| A key (`twg_...`) in an AI assistant | The backend, against a stored hash | Read the profile, fill the cart and order. Never change allergies, diet or keys |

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

**Search is ordinary code, not AI.** The menu has 46 foods, so a word list and typo matching (RapidFuzz) answer in a few milliseconds, cost nothing and give the same answer every time. The AI will turn a sentence into filters; it will not decide which dishes match.

**Typed words can only make a search safer.** "Jain" or "no egg" adds to the person's own diet and allergies. Nothing typed can remove one.

**A word may be unfinished.** While someone types, "bir" already means biryani. Bad news such as "not found" waits until they stop for 0.7 seconds. AI assistants send finished words, so for them this is off. A test types every dish, cuisine, restaurant and Hindi word letter by letter and fails if any step loses it.

**Spelling is matched by sound.** "Panir", "chikan", "vadapav" and "पनीर" all work, and "no penuts" still removes peanuts. Words that only look similar, such as "beer" and biryani, are listed in `words.toml` and never guessed.

**An empty result explains itself.** Every limit is a separate test, so the search can lift one at a time and say, for example, "raise the price to 184 and you get 3 dishes". It never offers to lift diet, allergies or opening status. Random tests check that this advice is true.

**It does not guess.** "Spice House 7" does not exist, so the search returns similar names. The menu has no data about onion, so "no onion" is reported as something it cannot check.
