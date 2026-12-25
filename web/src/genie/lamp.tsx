"use client";

import { motion, useReducedMotion } from "motion/react";

const PUFFS = [0, 0.5, 1];

/** Genie's home. While it thinks, someone rubs the lamp and smoke comes out. */
export function MagicLamp({ busy = false }: { busy?: boolean }) {
  const calm = useReducedMotion();
  return (
    <svg viewBox="0 0 120 110" aria-hidden="true" className="size-full overflow-visible">
      {busy && !calm ? (
        PUFFS.map((delay) => (
          <motion.circle
            key={delay}
            cx="108"
            cy="44"
            r="7"
            fill="#ffd766"
            initial={{ opacity: 0, scale: 0.3 }}
            animate={{ opacity: [0, 0.9, 0], scale: [0.3, 1.2, 2.1], x: [0, 4, -8], y: [0, -20, -46] }}
            transition={{ duration: 1.5, delay, repeat: Infinity, ease: "easeOut" }}
          />
        ))
      ) : (
        <path d="M108 40C98 30 116 24 106 12" stroke="#ffd766" strokeWidth="6" fill="none" strokeLinecap="round" className="smoke" />
      )}
      <motion.g
        style={{ transformBox: "fill-box", transformOrigin: "50% 100%" }}
        animate={busy && !calm ? { rotate: [-5, 5, -5] } : { rotate: 0 }}
        transition={{ duration: 0.45, repeat: busy ? Infinity : 0 }}
      >
        <path d="M30 58C22 42 4 44 6 60C8 74 24 76 36 74" stroke="#d98e04" strokeWidth="8" fill="none" strokeLinecap="round" />
        <path d="M28 56C40 42 76 42 86 54C94 54 102 48 112 42C109 62 98 76 80 82C66 90 50 90 40 82C30 76 24 66 28 56Z" fill="#f6b51b" />
        <path d="M40 58C48 49 66 48 76 53" stroke="#fff0bd" strokeWidth="6" fill="none" strokeLinecap="round" />
        <path d="M50 38H66L69 48H47Z" fill="#d98e04" />
        <circle cx="58" cy="33" r="6" fill="#f6b51b" />
        <path d="M50 86H68L76 100H42Z" fill="#d98e04" />
        <path d="M36 102H82" stroke="#f6b51b" strokeWidth="8" strokeLinecap="round" />
      </motion.g>
    </svg>
  );
}
