"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

/**
 * Talking with Genie. The browser turns speech into words and words into speech, so no sound goes
 * through our server. (Chrome sends it to Google for that, like every voice search.)
 *
 * One tap starts a conversation: Genie listens, answers aloud, and listens again. What was heard
 * is sent as a normal message, so a spoken yes counts exactly like a typed one: only right after
 * the bill, and a second time above ₹2,000.
 */

// The browser's types do not know this yet.
type Heard = { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> };
type Ear = {
  lang: string;
  interimResults: boolean;
  onresult: ((e: Heard) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};
type WithEars = Window & { SpeechRecognition?: new () => Ear; webkitSpeechRecognition?: new () => Ear };

const earOf = () => {
  const { SpeechRecognition, webkitSpeechRecognition } = window as WithEars;
  return SpeechRecognition ?? webkitSpeechRecognition;
};

/** Firefox cannot do it, so there the button is not shown at all. */
export const useCanTalk = () =>
  useSyncExternalStore(
    () => () => undefined,
    () => !!earOf() && "speechSynthesis" in window,
    () => false,
  );

export type SpeechLanguage = "en-IN" | "hi-IN";
export type Phase = "off" | "listening" | "thinking" | "speaking";
/** After this many silences in a row, nobody is there any more. */
const SILENCES = 2;
const REMEMBER = "genie-speech";

const PROBLEM: Record<string, string> = {
  "not-allowed": "Mic band hai. Browser mein allow karo.",
  "service-not-allowed": "Mic band hai. Browser mein allow karo.",
  "audio-capture": "Koi mic nahi mila.",
  network: "Awaaz samajhne ke liye internet chahiye.",
  "language-not-supported": "Yeh browser yeh bhasha nahi sunta.",
};

function remembered(): SpeechLanguage {
  try {
    return localStorage.getItem(REMEMBER) === "hi-IN" ? "hi-IN" : "en-IN";
  } catch {
    return "en-IN";
  }
}

export function useVoice(onHeard: (words: string) => void) {
  const [phase, setPhase] = useState<Phase>("off");
  const [words, setWords] = useState("");
  const [problem, setProblem] = useState("");
  const [language, setLanguage] = useState<SpeechLanguage>("en-IN");
  const ear = useRef<Ear | null>(null);
  const on = useRef(false);
  const silences = useRef(0);
  const heard = useRef(onHeard);
  const lang = useRef<SpeechLanguage>("en-IN");
  // The ear starts itself again after a silence.
  const restart = useRef<() => void>(() => undefined);
  useEffect(() => {
    heard.current = onHeard;
  });

  const stop = useCallback(() => {
    on.current = false;
    ear.current?.abort();
    ear.current = null;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setPhase("off");
    setWords("");
  }, []);

  const listen = useCallback(() => {
    const Ears = earOf();
    if (!Ears || !on.current) return;
    ear.current?.abort();
    window.speechSynthesis.cancel();
    const now = new Ears();
    ear.current = now;
    now.lang = lang.current;
    now.interimResults = true;
    let said = "";
    let final = false;
    now.onresult = ({ results }) => {
      said = Array.from(results, (r) => r[0].transcript).join(" ").trim();
      final = Array.from(results).every((r) => r.isFinal);
      setWords(said);
    };
    now.onerror = ({ error }) => {
      if (!PROBLEM[error]) return; // "no-speech" and "aborted" are normal.
      setProblem(PROBLEM[error]);
      stop();
    };
    now.onend = () => {
      if (ear.current !== now || !on.current) return;
      if (said && final) {
        silences.current = 0;
        setPhase("thinking");
        heard.current(said);
        return;
      }
      silences.current += 1;
      if (silences.current >= SILENCES) stop();
      else restart.current();
    };
    setWords("");
    setProblem("");
    setPhase("listening");
    now.start();
  }, [stop]);
  useEffect(() => {
    restart.current = listen;
  }, [listen]);

  const start = useCallback(() => {
    lang.current = remembered();
    setLanguage(lang.current);
    on.current = true;
    silences.current = 0;
    listen();
  }, [listen]);

  const choose = useCallback(
    (to: SpeechLanguage) => {
      lang.current = to;
      setLanguage(to);
      try {
        localStorage.setItem(REMEMBER, to);
      } catch {
        // Then it is asked again next time.
      }
      if (on.current) listen();
    },
    [listen],
  );

  /** Reads an answer aloud and then listens again. Does nothing if nobody is talking. */
  const answer = useCallback(
    (text: string) => {
      if (!on.current) return;
      if (!text) return listen();
      const speech = new SpeechSynthesisUtterance(text);
      const wanted: SpeechLanguage = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
      speech.lang = wanted;
      speech.voice = window.speechSynthesis.getVoices().find((v) => v.lang.replace("_", "-") === wanted) ?? null;
      speech.onend = speech.onerror = () => on.current && listen();
      setWords("");
      setPhase("speaking");
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(speech);
    },
    [listen],
  );

  useEffect(() => stop, [stop]);

  return {
    phase,
    words,
    problem,
    language,
    start,
    stop,
    choose,
    answer,
    /** Ends a sentence early, or interrupts Genie. */
    tap: () => (phase === "listening" ? ear.current?.stop() : phase === "speaking" ? listen() : undefined),
  };
}
