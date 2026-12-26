import assert from "node:assert/strict";
import { test } from "node:test";
import { fillBowls } from "./bowls";

const dishes = (...ids: string[]) => ids.map((id) => ({ id }));
const ids = (bowls: ({ id: string } | null)[]) => bowls.map((b) => b?.id ?? null);

test("dishes that stay do not move, and new ones fill the gaps", () => {
  assert.deepEqual(ids(fillBowls(dishes("a", "b", "c"), dishes("c", "x", "a"))), ["a", "x", "c"]);
  assert.deepEqual(ids(fillBowls([undefined, undefined, undefined], dishes("a", "b", "c"))), ["a", "b", "c"]);
  assert.deepEqual(ids(fillBowls(dishes("a", "b", "c"), dishes("a"))), ["a", null, null]);
});

test("a late answer never empties the plate", () => {
  // Asked while a, b and c lay there. When the answer came, another one had already put x, y and z.
  assert.deepEqual(ids(fillBowls(dishes("x", "y", "z"), dishes("a", "b", "c"))), ["a", "b", "c"]);
});
