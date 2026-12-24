# Architecture

This file grows with the project and describes only what exists now.

```
Browser -> Next.js website (web) -> FastAPI backend (backend) -> Postgres
                                                                    ^
                                     dataset files (data) -- pnpm db:setup
```

## Who is asking

| Someone comes with | Checked by | May do |
| --- | --- | --- |
| A login cookie on the website | Better Auth. It gives our server a signed pass that lasts 5 minutes; the backend checks the signature | Everything of their own |
| A key (`twg_...`) in an AI assistant | The backend, against a stored hash | Read the profile, and later order. Never change allergies, diet or keys |

## Decisions

**Postgres keeps people apart, not only our code.** Row-level security shows a transaction only the rows of its own person. Neon's normal login ignores such rules, so every request first gives up that power by becoming `twiggy_user`, a role that must obey them. Tests run queries without any `WHERE` and still see one person. Removing that one line makes 12 tests fail.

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

**Tables change only through migrations.** A test compares the migrations with the tables in code and fails if they differ.

**Loading is one transaction.** If anything goes wrong halfway, the old menu stays as it was. After loading, everything is read back and compared with the files.

**Business rules have versions.** The newest row in `policies` applies. If there is none, the backend refuses to start instead of guessing.

**Browsing uses a copy of the menu in memory.** After 30 seconds the next visitor starts a refresh in the background, so nobody who is typing waits for the database. If the database is down, the old copy is used for up to 5 minutes. Carts and orders will check the database itself.

**Search is ordinary code, not AI.** The menu has 46 foods, so a word list and typo matching (RapidFuzz) answer in a few milliseconds, cost nothing and give the same answer every time. The AI will turn a sentence into filters; it will not decide which dishes match.

**Typed words can only make a search safer.** "Jain" or "no egg" adds to the person's own diet and allergies. Nothing typed can remove one.

**A word may be unfinished.** While someone types, "bir" already means biryani. Bad news such as "not found" waits until they stop for 0.7 seconds. AI assistants send finished words, so for them this is off. A test types every dish, cuisine, restaurant and Hindi word letter by letter and fails if any step loses it.

**Spelling is matched by sound.** "Panir", "chikan", "vadapav" and "पनीर" all work, and "no penuts" still removes peanuts. Words that only look similar, such as "beer" and biryani, are listed in `words.toml` and never guessed.

**An empty result explains itself.** Every limit is a separate test, so the search can lift one at a time and say, for example, "raise the price to 184 and you get 3 dishes". It never offers to lift diet, allergies or opening status. Random tests check that this advice is true.

**It does not guess.** "Spice House 7" does not exist, so the search returns similar names. The menu has no data about onion, so "no onion" is reported as something it cannot check.
