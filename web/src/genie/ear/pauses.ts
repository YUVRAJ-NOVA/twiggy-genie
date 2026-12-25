import lists from "./pauses.json" with { type: "json" };

/**
 * Is someone done talking, or only thinking? People stop in the middle of a wish, and a fixed
 * silence cannot tell the two apart. Three things decide how long Genie waits:
 *
 *   the words   "300 ke andar aur" goes on, "dikhao" is over
 *   the sound   a model hears "umm" and a voice that stays up, also where no word was written
 *   the person  slow speakers get more time, see `Pace`
 */

/** What the words alone say about the end of a sentence. */
export type Reading = "nothing" | "wait_a_moment" | "goes_on" | "unclear" | "over";
/** What the model made of the sound. It needs a moment, and many phones cannot run it. */
export type Sounds = "finished" | "unfinished" | "unknown";

const PHRASES = Object.fromEntries((["wait_a_moment", "goes_on", "is_over"] as const).map((k) => [k, new Set(lists[k])])) as Record<"wait_a_moment" | "goes_on" | "is_over", Set<string>>;
const SOUNDS = new Set(lists.sounds);
const LONGEST = Math.max(...Object.values(PHRASES).flatMap((s) => [...s].map((p) => p.split(" ").length)));

// "Ummmm" is "umm".
const word = (w: string) => w.toLowerCase().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}\p{M}]+$/gu, "").replace(/(\p{L})\1{2,}/gu, "$1$1");
const wordsOf = (said: string) => said.split(/\s+/).map(word).filter(Boolean);

/** The longest phrase at the end wins: "chahiye" is over, "mujhe chahiye" is not. */
export function read(said: string): Reading {
  let words = wordsOf(said);
  if (words.length === 0) return "nothing";
  if (words.every((w) => SOUNDS.has(w))) return "wait_a_moment";
  if (SOUNDS.has(words[words.length - 1])) return "goes_on";
  words = words.filter((w) => !SOUNDS.has(w));
  for (let n = Math.min(LONGEST, words.length); n > 0; n--) {
    const end = words.slice(-n).join(" ");
    if (PHRASES.wait_a_moment.has(end)) return "wait_a_moment";
    if (PHRASES.goes_on.has(end)) return "goes_on";
    if (PHRASES.is_over.has(end)) return "over";
  }
  if (/[?।]\s*$/.test(said)) return "over";
  return /(,|\.\.\.|…)\s*$/.test(said) ? "goes_on" : "unclear";
}

/** Only "umm" or "ek minute", so there is nothing to answer yet. */
export function onlyThinking(said: string): boolean {
  let rest = ` ${wordsOf(said).filter((w) => !SOUNDS.has(w)).join(" ")} `;
  for (const phrase of [...PHRASES.wait_a_moment].sort((a, b) => b.length - a.length)) rest = rest.replaceAll(` ${phrase} `, "  ").replaceAll(`  ${phrase} `, "  ");
  return !rest.trim();
}

/** For the screen. The server gets every word, because "haan umm" is not a clear yes. */
export const withoutSounds = (said: string) =>
  said
    .split(/\s+/)
    .filter((w) => !SOUNDS.has(word(w)))
    .join(" ") || said;

const OFTEN = 0.35;
const LONGEST_PAUSE = 4500;

/** How long this person usually stops and then goes on, in milliseconds. */
export class Pace {
  usual: number;
  constructor(usual = 0) {
    this.usual = usual;
  }
  wentOnAfter(ms: number) {
    this.usual = this.usual + (Math.min(ms, LONGEST_PAUSE) - this.usual) * OFTEN;
  }
  /** Said it all in one go, so slowly back to normal. */
  inOneGo() {
    this.usual *= 0.92;
  }
}

/** How long it may be quiet before the sentence counts as finished. */
export function patience(reading: Exclude<Reading, "nothing">, sounds: Sounds, pace: number, care = 1): number {
  const usual = lists.milliseconds[reading][sounds] * care;
  const own = reading === "over" ? pace * 0.6 : pace * 1.3;
  return Math.round(Math.max(usual, Math.min(own, LONGEST_PAUSE)));
}
