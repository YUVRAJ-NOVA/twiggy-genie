# Architecture

This file grows with the project and describes only what exists now.

```
Browser -> Next.js website (web) -> FastAPI backend (backend) -> dataset files (data)
```

- The browser never calls the backend directly. The website's server does, so keys and internal addresses stay private.
- The backend checks the whole dataset before it starts. An unknown allergen or a contradictory diet label stops it, because guessing could lead to an unsafe order.
- Settings come from environment variables. Secrets use a type that hides them in logs.
- `backend/twiggy/safety.py` is the only place that decides whether a person may be offered a dish. The website never filters dishes itself; it only shows what the backend allowed.
- When someone bans an allergen, the backend keeps the dishes that are still safe and replaces only the others.
