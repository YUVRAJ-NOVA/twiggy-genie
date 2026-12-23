"use client";

import { motion } from "motion/react";
import { HEAT } from "./heat";

const BODY = "M22 26C60 6 210 4 292 44C214 58 66 66 26 48C10 42 10 32 22 26Z";

/** A chilli that fills up. Underneath it is a normal range input, so keys and screen readers work. */
export function HeatSlider({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  const full = 8 + (value / (HEAT.length - 1)) * 92;
  return (
    <div className="relative h-16 w-full rounded-full bg-white px-5 shadow-[3px_5px_0_var(--heat-deep)] has-focus-visible:outline-4 has-focus-visible:outline-offset-3 has-focus-visible:outline-coal">
      <svg viewBox="0 0 300 64" preserveAspectRatio="none" aria-hidden="true" className="size-full py-1.5">
        <clipPath id="chilli">
          <path d={BODY} />
        </clipPath>
        <path d="M20 30C10 30 6 22 0 14" stroke="#3f7d2a" strokeWidth="7" fill="none" strokeLinecap="round" />
        <path d={BODY} fill="#eadfd3" />
        <g clipPath="url(#chilli)">
          <motion.rect
            y="0"
            height="64"
            fill="#d9261c"
            initial={false}
            animate={{ width: full * 3 }}
            transition={{ type: "spring", stiffness: 260, damping: 24 }}
          />
          <path d="M30 28C90 14 190 16 246 32" stroke="#fff" strokeOpacity=".5" strokeWidth="5" fill="none" strokeLinecap="round" />
        </g>
        <path d="M12 40C10 28 20 20 34 22C28 30 30 44 36 52C24 54 14 50 12 40Z" fill="#4f9a35" />
      </svg>
      <input
        type="range"
        min={0}
        max={HEAT.length - 1}
        step={1}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        aria-label="How spicy"
        aria-valuetext={`${HEAT[value].say}, ${value} of 5`}
        className="absolute inset-0 size-full cursor-pointer opacity-0"
      />
      <motion.span
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 -mt-5 -ml-5 grid size-10 place-items-center rounded-full bg-coal font-display text-lg font-bold text-white"
        initial={false}
        animate={{ left: `${11 + (value / 5) * 78}%` }}
        transition={{ type: "spring", stiffness: 420, damping: 24 }}
      >
        {value}
      </motion.span>
    </div>
  );
}
