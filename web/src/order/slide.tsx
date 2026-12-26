"use client";

import { animate, motion, useMotionValue, useTransform } from "motion/react";
import { useRef } from "react";
import { Scooter } from "./scooter";

const RIDER = 76;
const FAR_ENOUGH = 0.82;

/** Ride the scooter home to order. A tap by accident does nothing; the keyboard works too. */
export function SlideToOrder({ words: say, busy, disabled, onOrder }: { words: string; busy: boolean; disabled: boolean; onOrder: () => void }) {
  const road = useRef<HTMLDivElement>(null);
  const x = useMotionValue(0);
  const words = useTransform(x, [0, 90], [1, 0]);
  const gone = useTransform(x, (v) => (v < 2 ? 0 : v + RIDER / 2));
  const end = () => (road.current?.clientWidth ?? 0) - RIDER;

  function ride() {
    if (busy || disabled) return;
    animate(x, end(), { type: "spring", stiffness: 160, damping: 22 });
    onOrder();
  }
  const back = () => animate(x, 0, { type: "spring", stiffness: 300, damping: 26 });

  return (
    <div
      ref={road}
      className={`relative h-18 overflow-hidden rounded-full bg-coal text-white has-focus-visible:outline-4 has-focus-visible:outline-offset-3 has-focus-visible:outline-coal ${disabled ? "opacity-40" : ""}`}
    >
      <motion.span aria-hidden="true" style={{ width: gone }} className="absolute inset-y-0 left-0 bg-[#12803c]" />
      <span aria-hidden="true" className="absolute inset-x-6 bottom-4 border-t-3 border-dashed border-white/35" />
      <motion.span style={{ opacity: words }} className="absolute inset-0 grid place-items-center pr-14 pb-3 pl-20 font-display text-base font-bold whitespace-nowrap min-[360px]:text-xl">
        {busy ? "One moment…" : say}
      </motion.span>
      <svg viewBox="0 0 40 40" aria-hidden="true" className="absolute top-3 right-4 size-10">
        <path d="M4 20L20 6L36 20V36H4Z" fill="#ffc72c" />
        <path d="M2 21L20 5L38 21" fill="none" stroke="#d9261c" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="16" y="23" width="9" height="13" rx="1.5" fill="#1d1410" />
      </svg>
      <motion.button
        type="button"
        aria-label="Order now"
        disabled={busy || disabled}
        drag={busy || disabled ? false : "x"}
        dragConstraints={road}
        dragElastic={0}
        dragMomentum={false}
        style={{ x }}
        onDragEnd={() => (x.get() >= end() * FAR_ENOUGH ? ride() : back())}
        // A click without a mouse or finger comes from the keyboard or a screen reader.
        onClick={(e) => {
          if (e.detail === 0) ride();
          else if (x.get() < 4) animate(x, [0, 34, 0], { duration: 0.6 });
        }}
        className="absolute inset-y-0 left-0 grid cursor-grab touch-none place-items-center outline-none active:cursor-grabbing"
      >
        <svg viewBox="0 0 90 70" aria-hidden="true" style={{ width: RIDER }} className="px-1.5">
          <Scooter line="#fffdf8" />
        </svg>
      </motion.button>
    </div>
  );
}
