import assert from "node:assert/strict";
import { test } from "node:test";
import { onlyThinking, Pace, patience, read, type Reading, withoutSounds } from "./pauses.ts";

const cases: Record<Reading, string[]> = {
  nothing: ["", " , "],
  wait_a_moment: ["umm", "ummmm hmm", "ek minute", "pizza ruko", "kuch teekha ek second", "wait", "एक मिनट", "उम्म"],
  goes_on: [
    "mujhe kuch", "300 ke andar aur", "I want", "show me", "paneer tikka and", "something spicy but", "get me a", "mujhe chahiye", "300 ke", "kuch teekha dikhao umm", "order karo matlab", "haan umm", "haan par",
    "add two dosas,", "biryani...", "मुझे कुछ", "तीन सौ के अंदर और", "मुझे चाहिए", "कुछ तीखा दिखाओ लेकिन", "I am allergic to", "show me something", "what is the",
  ],
  over: [
    "kuch teekha dikhao", "haan kar do", "yes", "Order it", "where is my order?", "where is my order", "mujhe paneer chahiye", "cancel my order please", "umm kuch meetha dikhao", "order cancel karo", "chicken biryani for two",
    "मेरा ऑर्डर कहाँ है", "दो मसाला डोसा दे दो", "हाँ", "kitna time lagega?", "order kahan hai",
  ],
  unclear: ["paneer tikka", "something spicy under 300", "300 ke andar", "make it two", "मसाला डोसा", "Rose Villa Juhu"],
};
for (const [reading, all] of Object.entries(cases)) for (const said of all) test(`"${said}" -> ${reading}`, () => assert.equal(read(said), reading));

test("only thinking is not a message", () => {
  for (const said of ["umm", "ek minute", "ruko ruko", "hmm wait wait", "एक मिनट उम्म"]) assert.ok(onlyThinking(said), said);
  for (const said of ["haan umm", "ek minute kuch sasta", "ruko cancel karo", "do"]) assert.ok(!onlyThinking(said), said);
});

test("the screen shows it without the sounds", () => {
  assert.equal(withoutSounds("umm kuch teekha, uhh 300 ke andar"), "kuch teekha, 300 ke andar");
  assert.equal(withoutSounds("umm"), "umm");
});

test("nobody waits long after a clear end, and nobody is cut off in the middle", () => {
  assert.ok(patience("over", "finished", 0) < 800);
  assert.ok(patience("over", "unfinished", 0) < patience("unclear", "unfinished", 0));
  for (const s of ["finished", "unfinished", "unknown"] as const) {
    assert.ok(patience("over", s, 0) < patience("unclear", s, 0));
    assert.ok(patience("unclear", s, 0) < patience("goes_on", s, 0));
  }
});

test("a slow speaker gets more time, and it wears off", () => {
  const pace = new Pace();
  for (let i = 0; i < 6; i++) pace.wentOnAfter(2600);
  assert.ok(patience("unclear", "unknown", pace.usual) > 2600);
  assert.ok(patience("over", "unknown", pace.usual) < 1700);
  for (let i = 0; i < 40; i++) pace.inOneGo();
  assert.equal(patience("unclear", "unknown", pace.usual), patience("unclear", "unknown", 0));
});
