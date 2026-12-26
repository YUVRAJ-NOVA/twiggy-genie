# How AI was used

I built this project with an AI coding assistant, Claude. It wrote most of the code, the tests and the drawings. I decided what to build, ran every version on my own PC, tried to break it, and sent back what was wrong. Nothing went online before I had run it myself.

## Who did what

| | Claude | Me |
| --- | --- | --- |
| Plan | Proposed the stack, the phases and the trade-offs | Chose the order and what to leave out |
| Code and tests | Wrote most of it, one small phase at a time | Ran `pnpm check` and the app on Windows after each phase, committed and pushed |
| Design | Drew the thali, the 46 foods and the icons in code | Accepted, changed or refused each version |
| Finding mistakes | Tests, evals, reading every eval answer | Real use on a PC and a phone, real chats with Genie, a real order from Claude |
| Accounts and secrets | Never saw a key or a password | Neon, Vercel and Gemini, with the secrets only in `.env` and on Vercel |

## Log

| Date | What was built | What I found or decided, and what it changed |
| --- | --- | --- |
| 23 to 24 Dec | Skeleton, home page, database, search, accounts | The first page looked too basic, so it became the thali with the heat slider. Results had to come while typing. Moving to another city must ask first |
| 25 Dec | Cart, bill, confirmation id, orders, MCP server, first deployment | I asked for a few minutes in which an order can still be held, changed or cancelled, with the money worked out |
| 25 Dec | Genie and the evals | My own chat with Genie went wrong: "make it 1000" changed the budget. It is now a test, see [EVALS.md](EVALS.md) |
| 25 to 26 Dec | Three languages and voice | People say "umm" while they think, so Genie has to wait. Labels are in English, only the first screen stays playful |
| 26 Dec | Orders with friends, sign-in for Claude and ChatGPT | Nobody orders food from a code editor, so setup for coding tools was removed. On the live site, Connect showed raw text to me; that became a fix and a live check |
| 26 Dec | Weather, all restaurants, menus and sizes, every screen size | I asked if we really used the whole dataset. We did not: sizes and menus were hidden. I also refused a new layout of the first screen |
| 26 Dec | Honest reasons, fish allergy, documents | Reading the eval answers again showed a wrong claim that our own judge had passed |

## AI inside the product

- Genie uses Gemini through its free plan. A small model answers most messages, a larger one takes over when someone is upset or asks for a lot.
- A small open model, [Smart Turn](https://github.com/pipecat-ai/smart-turn), runs in the browser and hears if someone is still thinking.
- No AI decides what is safe, reads a yes, places an order or marks the evals. That is plain code.
