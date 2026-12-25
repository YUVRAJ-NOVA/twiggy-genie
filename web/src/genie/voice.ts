"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { type About, type Ear, Listener } from "./ear/listener";
import { Pace, type Reading, withoutSounds } from "./ear/pauses";
import { isPhone, Sound } from "./ear/sound";

/**
 * Talking with Genie. The browser turns speech into words and words into speech, so no sound goes
 * through our server. (Chrome sends it to Google for that, like every voice search.)
 *
 * One tap starts a conversation: Genie listens, answers aloud, and listens again. `Listener`
 * decides when a sentence is over. What was heard is sent as a normal message, so a spoken yes
 * counts exactly like a typed one: only right after the bill, and a second time above ₹2,000.
 */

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
/** What Genie makes of the pause, and in how many milliseconds the sentence ends. */
export type Pause = { reading: Reading; left: number; id: number };
const LANGUAGE = "genie-speech";
const PACE = "genie-pace";

const PROBLEM: Record<string, string> = {
  "not-allowed": "The microphone is blocked. Allow it in your browser.",
  "service-not-allowed": "The microphone is blocked. Allow it in your browser.",
  "audio-capture": "No microphone found.",
  network: "I need the internet to understand speech.",
  "language-not-supported": "This browser does not understand that language.",
};

function remembered(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Then it is asked or learned again next time.
  }
}

export function useVoice(onHeard: (words: string, early: boolean) => void) {
  const [phase, setShown] = useState<Phase>("off");
  const [words, setWords] = useState("");
  const [pause, setPause] = useState<Pause | null>(null);
  const [problem, setProblem] = useState("");
  const [language, setLanguage] = useState<SpeechLanguage>("en-IN");
  const heard = useRef(onHeard);
  const parts = useRef<{ listener: Listener; sound: Sound } | null>(null);
  const lang = useRef<SpeechLanguage>("en-IN");
  const about = useRef<About>({});
  // Answers arrive long after the render that asked for them, so they look here.
  const phaseNow = useRef<Phase>("off");
  const speaking = useRef<SpeechSynthesisUtterance | null>(null);
  const setPhase = useCallback((to: Phase) => {
    phaseNow.current = to;
    setShown(to);
  }, []);
  const hush = useCallback(() => {
    speaking.current = null;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  }, []);
  useEffect(() => {
    heard.current = onHeard;
  });

  const stop = useCallback(() => {
    parts.current?.listener.off();
    parts.current?.sound.stop();
    hush();
    setPhase("off");
    setWords("");
    setPause(null);
  }, [hush, setPhase]);

  const listen = useCallback(() => {
    if (!parts.current) return;
    hush();
    setWords("");
    setPause(null);
    setPhase("listening");
    parts.current.sound.fresh();
    parts.current.listener.listen(lang.current, about.current);
  }, [hush, setPhase]);

  const start = useCallback(() => {
    const Ears = earOf();
    if (!Ears) return;
    if (!parts.current) {
      const sound = new Sound(
        (on) => listener.voice(on),
        (over) => listener.sounded(over),
      );
      const pace = new Pace(Number(remembered(PACE)) || 0);
      const listener: Listener = new Listener(
        () => new Ears(),
        {
          started: () => void sound.start(),
          words: (said) => setWords(withoutSounds(said)),
          waiting: (reading, left) => setPause((p) => ({ reading, left, id: (p?.id ?? 0) + 1 })),
          heard: (said, early) => {
            remember(PACE, String(Math.round(pace.usual)));
            setPause(null);
            setPhase("thinking");
            sound.fresh();
            heard.current(said, early);
          },
          gone: () => stop(),
          problem: (error) => {
            if (!PROBLEM[error]) return; // "no-speech" and "aborted" are normal.
            setProblem(PROBLEM[error]);
            stop();
          },
        },
        { steady: !isPhone(), pace },
      );
      parts.current = { listener, sound };
    }
    lang.current = remembered(LANGUAGE) === "hi-IN" ? "hi-IN" : "en-IN";
    setLanguage(lang.current);
    setProblem("");
    parts.current.listener.fresh();
    listen();
  }, [listen, setPhase, stop]);

  const choose = useCallback(
    (to: SpeechLanguage) => {
      lang.current = to;
      setLanguage(to);
      remember(LANGUAGE, to);
      if (["listening", "speaking"].includes(phaseNow.current)) listen();
    },
    [listen],
  );

  /** Reads an answer aloud and then listens again. Does nothing if nobody is talking. */
  const answer = useCallback(
    (text: string, now: About) => {
      if (phaseNow.current === "off" || !parts.current) return;
      about.current = now;
      if (parts.current.listener.answered(now)) {
        // They were not done. The rest of their sentence is more important than our answer.
        setPhase("listening");
        return;
      }
      if (!text) return listen();
      const speech = new SpeechSynthesisUtterance(text);
      const wanted: SpeechLanguage = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
      speech.lang = wanted;
      speech.voice = window.speechSynthesis.getVoices().find((v) => v.lang.replace("_", "-") === wanted) ?? null;
      // If someone tapped or left in the meantime, that goes on from there.
      speech.onend = speech.onerror = () => speaking.current === speech && listen();
      setWords("");
      setPause(null);
      setPhase("speaking");
      hush();
      speaking.current = speech;
      window.speechSynthesis.speak(speech);
    },
    [hush, listen, setPhase],
  );

  useEffect(() => stop, [stop]);

  return {
    phase,
    words,
    pause,
    problem,
    language,
    start,
    stop,
    choose,
    answer,
    /** The person tapped a button in the chat instead of talking. */
    tapped: () => {
      if (phaseNow.current === "off") return;
      parts.current?.listener.pause();
      hush();
      setWords("");
      setPause(null);
      setPhase("thinking");
    },
    /** Ends a sentence early, or interrupts Genie. */
    tap: () => (phase === "listening" ? parts.current?.listener.done() : phase === "speaking" ? listen() : undefined),
  };
}
