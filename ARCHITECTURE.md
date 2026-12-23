# Architecture

This file grows with the project and describes only what exists now.

```
Browser -> Next.js website (web) -> FastAPI backend (backend) -> Postgres
                                                                    ^
                                     dataset files (data) -- pnpm db:setup
```

## Decisions

**The browser never calls the backend directly.** The website's server does, so internal addresses stay private.

**One file decides what is safe.** `backend/twiggy/safety.py` is the only place that says whether a person may be offered a dish. The website never filters dishes itself. When someone bans an allergen, the backend keeps the dishes that are still safe and replaces only the others.

**Unsafe data is stopped twice.** The loader rejects unknown allergens and contradictory labels. Postgres has the same rules as constraints, so a bug or a manual edit cannot store a veg dish that contains egg.

**Tables change only through migrations.** A test compares the migrations with the tables in code and fails if they differ.

**Loading is one transaction.** If anything goes wrong halfway, the old menu stays as it was. After loading, everything is read back and compared with the files.

**Business rules have versions.** The newest row in `policies` applies. If there is none, the backend refuses to start instead of guessing.

**Browsing uses a copy of the menu that is at most 30 seconds old.** This keeps the home page fast. Carts and orders will check the database itself.
