import { onlyThinking, Pace, patience, read, type Reading, type Sounds } from "./pauses.ts";

/**
 * Collects what someone says until the sentence is really over. It knows nothing about React or
 * the page, so the tests can talk to it.
 */

// The browser's types do not know this yet.
export type Heard = { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> };
export type Ear = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onstart: (() => void) | null;
  onresult: ((e: Heard) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

export type Tell = {
  /** The microphone is open. */
  started: () => void;
  words: (said: string) => void;
  /** The sentence ends in so many milliseconds, if nothing more comes. */
  waiting: (reading: Reading, left: number) => void;
  /** `early` words were said before the last answer was there, so they cannot be a yes to it. */
  heard: (said: string, early: boolean) => void;
  /** Nobody is there any more. */
  gone: () => void;
  problem: (error: string) => void;
};

export type About = {
  /** More than 1 where being cut off is worse: before money, or for an address. */
  care?: number;
  /** An order can still be changed, so "ruko" is not thinking but a wish. */
  ordered?: boolean;
};

/** After this many silences in a row, nobody is there any more. */
const SILENCES = 2;
/** A pause, not the usual gap between two words. */
const PAUSE = 900;
/** A television is a voice that never stops. After this long without a word it does not count. */
const NOISE = 6000;
/** The voice went on this much longer than the words: an "ummm" that the browser did not write down. */
const HUM = 400;
/** Some browsers never send the last version of the words. */
const LAST_WORDS = 800;
/** If a browser ends at once, again and again. */
const NOT_AT_ONCE = 300;
const SURE_OVER = 0.5;
const SURE_NOT_OVER = 0.2;

const join = (...parts: string[]) => parts.join(" ").replace(/\s+/g, " ").trim();

export class Listener {
  readonly pace: Pace;
  private readonly makeEar: () => Ear;
  private readonly tell: Tell;
  private readonly steady: boolean;
  private ear: Ear | null = null;
  private lang = "";
  private mode: "off" | "listening" | "answering" = "off";
  private about: About = {};
  private early = false;
  // What earlier rounds of the browser heard, and what this one hears.
  private before = "";
  private now = "";
  private final = true;
  private used = 0;
  private results = 0;
  private silences = 0;
  private paused = false;
  private wordAt = 0;
  private soundAt = 0;
  private voiceOn = false;
  private hummed = false;
  private sounds: Sounds = "unknown";
  private closing = false;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private again: ReturnType<typeof setTimeout> | undefined;

  /** `steady`: the browser can listen on through a pause. Phones cannot, so there it starts again. */
  constructor(makeEar: () => Ear, tell: Tell, { steady, pace = new Pace() }: { steady: boolean; pace?: Pace }) {
    this.makeEar = makeEar;
    this.tell = tell;
    this.steady = steady;
    this.pace = pace;
  }

  private get said() {
    return join(this.before, this.now);
  }

  listen(lang: string, about: About = {}) {
    this.off();
    this.mode = "listening";
    this.lang = lang;
    this.about = about;
    this.open();
  }

  /** Someone new is there, or tapped. */
  fresh() {
    this.silences = 0;
  }

  off() {
    this.mode = "off";
    this.forget();
    this.early = false;
    this.close();
  }

  /** The person answered with a finger. */
  pause() {
    if (this.mode !== "listening") return;
    this.mode = "answering";
    this.forget();
    if (!this.steady) this.close();
  }

  /**
   * An answer is there. True if the person had not finished after all: then Genie does not talk
   * over them, and the rest of their sentence comes next.
   */
  answered(about: About): boolean {
    if (this.mode !== "answering") return false;
    this.about = about;
    const said = this.said;
    if (!said || (onlyThinking(said) && !about.ordered)) {
      this.off();
      return false;
    }
    this.mode = "listening";
    this.early = true;
    if (!this.ear) this.open();
    this.weigh();
    return true;
  }

  /** The person says that they are done. */
  done() {
    if (this.mode === "listening" && this.said) this.end();
  }

  // ---------- what the model for the sound says ----------

  voice(on: boolean) {
    this.voiceOn = on;
    this.soundAt = Date.now();
    if (on) this.sounds = "unknown";
    else this.hummed = !!this.said && this.soundAt - this.wordAt > HUM;
    this.weigh();
  }

  sounded(over: number) {
    if (this.voiceOn) return;
    this.sounds = over > SURE_OVER ? "finished" : over < SURE_NOT_OVER ? "unfinished" : "unknown";
    this.weigh();
  }

  // ---------- the browser's ear ----------

  private close() {
    const ear = this.ear;
    this.ear = null;
    clearTimeout(this.again);
    ear?.abort();
  }

  private forget() {
    clearTimeout(this.timer);
    this.before = this.now = "";
    this.final = true;
    this.used = this.results;
    this.closing = this.paused = this.voiceOn = this.hummed = false;
    this.sounds = "unknown";
  }

  private open() {
    const ear = this.makeEar();
    const openedAt = Date.now();
    this.ear = ear;
    this.used = this.results = 0;
    ear.lang = this.lang;
    ear.continuous = this.steady;
    ear.interimResults = true;
    ear.onstart = () => this.ear === ear && this.tell.started();
    ear.onresult = ({ results }) => {
      if (this.ear !== ear) return;
      this.results = results.length;
      const mine = Array.from(results).slice(this.used);
      this.final = mine.every((r) => r.isFinal);
      this.grew(join(...mine.map((r) => r[0].transcript)));
    };
    ear.onerror = ({ error }) => this.ear === ear && this.tell.problem(error);
    ear.onend = () => {
      if (this.ear !== ear) return;
      this.ear = null;
      this.before = this.said;
      this.now = "";
      this.final = true;
      if (this.closing) return this.finish();
      if (this.mode === "off" || (this.mode === "answering" && !this.steady)) return;
      if (this.mode === "listening" && !this.said && ++this.silences >= SILENCES) return this.leave();
      const soon = Date.now() - openedAt < NOT_AT_ONCE ? NOT_AT_ONCE : 0;
      if (soon) this.again = setTimeout(() => this.open(), soon);
      else this.open();
    };
    ear.start();
  }

  private grew(now: string) {
    const last = this.said;
    this.now = now;
    const said = this.said;
    if (said === last) {
      // The same words, but final now.
      if (this.closing) this.finish();
      return;
    }
    const at = Date.now();
    const quiet = at - Math.max(this.wordAt, this.soundAt);
    if (last && quiet > PAUSE) {
      this.pace.wentOnAfter(quiet);
      this.paused = true;
    }
    this.wordAt = at;
    this.sounds = "unknown";
    this.hummed = false;
    this.tell.words(said);
    if (this.closing) {
      // The last version of the words has a new end, for example "... aur".
      if (this.final) this.closing = false;
      else return;
    }
    this.weigh();
  }

  // ---------- is it over? ----------

  private weigh() {
    clearTimeout(this.timer);
    const said = this.said;
    let reading = read(said);
    // Both the length and the sound of it say so. One alone may be a slow microphone.
    if ((reading === "over" || reading === "unclear") && this.hummed && this.sounds === "unfinished") reading = "goes_on";
    if (this.mode !== "listening" || this.closing || reading === "nothing") return;
    const at = Date.now();
    if (this.voiceOn && at - this.wordAt < NOISE) {
      // Still a voice, but no words: "ummm".
      this.tell.waiting("goes_on", NOISE);
      this.timer = setTimeout(() => this.weigh(), this.wordAt + NOISE - at);
      return;
    }
    const quietSince = this.voiceOn ? this.wordAt : Math.max(this.wordAt, this.soundAt);
    const left = Math.max(0, quietSince + patience(reading, this.sounds, this.pace.usual, this.about.care) - at);
    this.tell.waiting(reading, left);
    this.timer = setTimeout(() => this.end(), left);
  }

  private end() {
    clearTimeout(this.timer);
    if (onlyThinking(this.said) && !this.about.ordered) {
      this.forget();
      this.tell.words("");
      if (++this.silences >= SILENCES) this.leave();
      return;
    }
    if (this.final || !this.ear) return this.finish();
    this.closing = true;
    this.ear.stop();
    this.timer = setTimeout(() => this.finish(), LAST_WORDS);
  }

  private finish() {
    const { said, early, paused } = this;
    const running = this.final;
    this.forget();
    this.silences = 0;
    this.early = false;
    this.mode = "answering";
    if (!paused) this.pace.inOneGo();
    // With words still open, this round would repeat them.
    if (!this.steady || !running) this.close();
    if (this.steady && !this.ear) this.open();
    this.tell.heard(said, early);
  }

  private leave() {
    this.off();
    this.tell.gone();
  }
}
