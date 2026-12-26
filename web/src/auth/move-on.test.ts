import assert from "node:assert/strict";
import { test } from "node:test";
import { moveOn } from "./move-on";

const authorize = new Request("https://twiggy.example/api/auth/oauth2/authorize?client_id=x");
const text = (body: unknown, status = 200) => Response.json(body, { status, headers: { "set-cookie": "a=1" } });

test("an app that opens the Allow page never shows text instead", async () => {
  const answer = await moveOn(authorize, text({ redirect: true, url: "/connect?sig=1" }));
  assert.equal(answer.status, 302);
  assert.equal(answer.headers.get("location"), "/connect?sig=1");
  assert.equal(answer.headers.get("set-cookie"), "a=1", "a renewed login is not lost");
  assert.equal(await answer.text(), "");
});

test("everything else stays as the library said it", async () => {
  const redirect = new Response(null, { status: 302, headers: { location: "/connect" } });
  assert.equal(await moveOn(authorize, redirect), redirect);
  const problem = text({ message: "no" }, 400);
  assert.equal(await moveOn(authorize, problem), problem);
  const odd = text({ redirect: false, url: "/x" });
  assert.equal(await moveOn(authorize, odd), odd);
  // The page itself presses "Allow" with a script and needs the text.
  const consent = text({ redirect: true, url: "https://claude.ai/back" });
  assert.equal(await moveOn(new Request("https://twiggy.example/api/auth/oauth2/consent", { method: "POST" }), consent), consent);
});
