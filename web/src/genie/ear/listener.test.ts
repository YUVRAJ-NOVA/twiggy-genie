import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import FakeTimers from "@sinonjs/fake-timers";
import { type Ear, Listener } from "./listener.ts";

/** A browser that hears exactly what the test says. */
class FakeEar implements Ear {
  static last: FakeEar;
  static opened = 0;
  lang = "";
  continuous = false;
  interimResults = false;
  onstart: Ear["onstart"] = null;
  onresult: Ear["onresult"] = null;
  onerror: Ear["onerror"] = null;
  onend: Ear["onend"] = null;
  all: { text: string; isFinal: boolean }[] = [];
  gone = false;
  start() {
    FakeEar.last = this;
    FakeEar.opened++;
  }
  stop() {
    for (const r of this.all) r.isFinal = true;
    this.send();
    this.end();
  }
  abort() {
    this.gone = true;
  }
  end() {
    if (!this.gone) this.onend?.();
  }
  send() {
    if (!this.gone) this.onresult?.({ results: this.all.map((r) => Object.assign([{ transcript: r.text }], { isFinal: r.isFinal })) });
  }
}

let heard: [string, boolean][] = [];
let gone = 0;
const make = (steady = true) =>
  new Listener(() => new FakeEar(), { started() {}, words() {}, waiting() {}, problem() {}, gone: () => gone++, heard: (said, early) => heard.push([said, early]) }, { steady });
const say = (text: string, isFinal = true) => {
  FakeEar.last.all.push({ text, isFinal });
  FakeEar.last.send();
};
const later = (ms: number) => {
  for (let left = ms; left > 0; left -= 50) clock.tick(Math.min(50, left));
};

// Not the timers of node:test, because in older versions of Node 20 they break.
let clock: ReturnType<typeof FakeTimers.install>;
afterEach(() => clock.uninstall());
beforeEach(() => {
  clock = FakeTimers.install({ now: 1_000_000, toFake: ["setTimeout", "clearTimeout", "Date"] });
  heard = [];
  gone = 0;
  FakeEar.opened = 0;
});

test("a clear sentence is answered at once", () => {
  make().listen("en-IN");
  say("kuch teekha dikhao");
  later(1100);
  assert.deepEqual(heard, [["kuch teekha dikhao", false]]);
});

test("thinking in the middle does not end it", () => {
  make().listen("en-IN");
  say("mujhe kuch");
  later(3000);
  say("umm");
  later(3000);
  say("teekha chahiye");
  later(2500);
  assert.deepEqual(heard, [["mujhe kuch umm teekha chahiye", false]]);
});

test("ek minute gives much more time", () => {
  make().listen("en-IN");
  say("ek minute");
  later(8000);
  assert.equal(heard.length, 0);
  say("paneer tikka dikhao");
  later(3000);
  assert.deepEqual(heard, [["ek minute paneer tikka dikhao", false]]);
});

test("only umm is never sent", () => {
  make().listen("en-IN");
  say("umm");
  later(9500);
  say("hmm");
  later(9500);
  assert.equal(heard.length, 0);
  assert.equal(gone, 1);
});

test("ruko after an order is a wish", () => {
  make().listen("en-IN", { ordered: true });
  say("ruko");
  later(9500);
  assert.deepEqual(heard, [["ruko", false]]);
});

test("a voice without words is still talking", () => {
  const l = make();
  l.listen("en-IN");
  say("kuch teekha dikhao");
  l.voice(true);
  later(3000);
  assert.equal(heard.length, 0);
  l.voice(false);
  l.sounded(0.02);
  later(1000);
  say("aur sasta bhi dikhao");
  l.voice(false);
  l.sounded(0.9);
  later(1800);
  assert.deepEqual(heard, [["kuch teekha dikhao aur sasta bhi dikhao", false]]);
});

test("an umm that nobody wrote down gives time, a slow browser does not", () => {
  const l = make();
  l.listen("en-IN");
  l.voice(true);
  say("kuch teekha dikhao");
  later(900);
  l.voice(false);
  l.sounded(0.02);
  later(2900);
  assert.equal(heard.length, 0);
  say("300 ke andar");
  later(150);
  l.voice(false);
  l.sounded(0.9);
  // They just made a long pause, so Genie already gives them a bit more.
  later(1900);
  assert.deepEqual(heard, [["kuch teekha dikhao 300 ke andar", false]]);
});

test("a television cannot hold it up for ever", () => {
  const l = make();
  l.listen("en-IN");
  say("order karo");
  l.voice(true);
  later(6500);
  assert.equal(heard.length, 1);
});

test("a phone stops listening at every pause, and nothing gets lost", () => {
  make(false).listen("en-IN");
  say("300 ke andar aur");
  FakeEar.last.end();
  later(400);
  assert.equal(FakeEar.opened, 2);
  say("jaldi wala dikhao");
  FakeEar.last.end();
  later(1500);
  assert.deepEqual(heard, [["300 ke andar aur jaldi wala dikhao", false]]);
});

test("words that come while Genie is thinking are the next message, but never a yes", () => {
  const l = make();
  l.listen("en-IN");
  say("kuch teekha mangwa do");
  later(1100);
  say("haan");
  later(500);
  assert.equal(l.answered({ care: 1.3 }), true);
  later(1500);
  assert.deepEqual(heard, [
    ["kuch teekha mangwa do", false],
    ["haan", true],
  ]);
  assert.equal(l.answered({}), false);
});

test("words that are not final yet are finished first, and never sent twice", () => {
  const l = make();
  l.listen("en-IN");
  say("paneer tikka dikhao", false);
  later(1100);
  assert.deepEqual(heard, [["paneer tikka dikhao", false]]);
  later(3000);
  assert.equal(l.answered({}), false);
});

test("the last version of the words may go on after all", () => {
  make().listen("en-IN");
  say("paneer tikka dikhao", false);
  FakeEar.last.stop = () => {
    FakeEar.last.all = [{ text: "paneer tikka dikhao aur", isFinal: true }];
    FakeEar.last.send();
  };
  later(1500);
  assert.equal(heard.length, 0);
  say("ek coke de do");
  later(3000);
  assert.deepEqual(heard, [["paneer tikka dikhao aur ek coke de do", false]]);
});

test("nobody there: it stops by itself, also if the browser ends at once", () => {
  make().listen("en-IN");
  FakeEar.last.end();
  later(400);
  FakeEar.last.end();
  assert.equal(gone, 1);
  assert.equal(FakeEar.opened, 2);
});

test("Genie learns that someone speaks slowly", () => {
  const l = make();
  for (let i = 0; i < 5; i++) {
    l.listen("en-IN");
    say("mujhe");
    later(2800);
    say("paneer tikka");
    later(4600);
  }
  heard = [];
  l.listen("en-IN");
  say("paneer tikka");
  later(2300);
  assert.equal(heard.length, 0);
});
