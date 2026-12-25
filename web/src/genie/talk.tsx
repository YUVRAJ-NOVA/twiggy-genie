"use client";

import { motion, useReducedMotion } from "motion/react";
import { dataOf, type GenieMessage, type Language, textOf } from "./api";
import { MagicLamp } from "./lamp";
import type { Phase, SpeechLanguage, useVoice } from "./voice";

const ORDER: Record<Language, string> = { en: "Shall I order it?", hinglish: "Order kar doon?", hi: "ऑर्डर कर दूँ?" };
const RUPEES: Record<Language, string> = { en: "rupees", hinglish: "rupaye", hi: "रुपये" };
const NAMED = 3;

/** What the ear needs, if the eye is somewhere else: the dishes, the total and the question. */
export function aloud(message: GenieMessage): string {
  const language = dataOf(message, "language") ?? "en";
  const bill = dataOf(message, "bill");
  const ask = dataOf(message, "ask");
  const cards = dataOf(message, "dishes");
  const name = (full: string) => full.replace(/ \(.*\)$/, "");
  const parts = [
    textOf(message),
    cards && cards.slice(0, NAMED).map((d) => `${name(d.name)}, ₹${d.price}`).join(". "),
    bill && `${bill.lines.map((l) => `${l.quantity} ${name(l.name)}`).join(", ")}. ₹${bill.total}.`,
    bill?.warnings.join(" "),
    bill && ORDER[language],
    ask?.question,
    ask && !ask.yes && ask.options.map((o) => o.text).join(", "),
  ];
  return parts
    .filter(Boolean)
    .join(" ")
    .replace(/₹(\d+)/g, `$1 ${RUPEES[language]}`);
}

const DOING: Record<Phase, string> = { off: "", listening: "Bolo…", thinking: "Soch raha hoon…", speaking: "" };

/** Takes the place of the text field while someone talks. */
export function TalkBar({ voice }: { voice: ReturnType<typeof useVoice> }) {
  const { phase, words, language } = voice;
  const calm = useReducedMotion();
  return (
    <div className="relative grid justify-items-center gap-2 px-4 pt-2 pb-[max(1rem,env(safe-area-inset-bottom))]">
      <p aria-live="polite" className="line-clamp-2 min-h-8 px-10 text-center font-display text-xl leading-tight font-semibold text-balance">
        {words || <span className="text-white/65">{DOING[phase]}</span>}
      </p>
      <button type="button" onClick={voice.tap} aria-label={phase === "speaking" ? "Interrupt Genie" : "I am done talking"} className="focus-ring relative grid size-28 cursor-pointer place-items-center rounded-full">
        {phase === "listening" &&
          !calm &&
          [0, 0.6].map((delay) => (
            <motion.span key={delay} className="absolute inset-2 rounded-full bg-[#ffc72c]" animate={{ scale: [1, 1.5], opacity: [0.45, 0] }} transition={{ duration: 1.4, delay, repeat: Infinity, ease: "easeOut" }} />
          ))}
        <motion.span
          className={`relative grid size-24 place-items-center rounded-full border-4 transition-colors ${phase === "speaking" ? "border-[#ffc72c] bg-[#3a1c0d]" : phase === "listening" ? "border-white bg-[#a8231a]" : "border-white/25 bg-[#3a1c0d]"}`}
          animate={phase === "speaking" && !calm ? { scale: [1, 1.06, 0.98, 1.04, 1] } : { scale: 1 }}
          transition={{ duration: 0.8, repeat: phase === "speaking" ? Infinity : 0 }}
        >
          <span className="block size-14">
            <MagicLamp busy={phase === "thinking"} />
          </span>
        </motion.span>
      </button>
      <fieldset className="absolute bottom-[max(1.25rem,env(safe-area-inset-bottom))] left-4 flex rounded-full bg-white/12 p-1 font-display font-semibold">
        <legend className="sr-only">Language to listen for</legend>
        {(
          [
            ["en-IN", "EN"],
            ["hi-IN", "हिं"],
          ] as [SpeechLanguage, string][]
        ).map(([to, label]) => (
          <button key={to} type="button" aria-pressed={language === to} aria-label={to === "en-IN" ? "English and Hinglish" : "Hindi"} onClick={() => voice.choose(to)} className={`focus-ring grid h-10 min-w-11 cursor-pointer place-items-center rounded-full px-2 ${language === to ? "bg-[#ffc72c] text-coal" : ""}`}>
            {label}
          </button>
        ))}
      </fieldset>
      <button type="button" onClick={voice.stop} aria-label="Type instead" className="focus-ring absolute right-4 bottom-[max(1.25rem,env(safe-area-inset-bottom))] grid size-12 cursor-pointer place-items-center rounded-full bg-white/12">
        <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <rect x="2.5" y="6" width="19" height="12.5" rx="2.5" />
          <path d="M6.5 10H6.6M10.2 10H10.3M13.8 10H13.9M17.4 10H17.5M8 14.5H16" />
        </svg>
      </button>
    </div>
  );
}

export function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="size-7" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
      <rect x="8.5" y="2.5" width="7" height="12" rx="3.5" fill="currentColor" />
      <path d="M5 11.5C5 20 19 20 19 11.5M12 18V21.5" />
    </svg>
  );
}
