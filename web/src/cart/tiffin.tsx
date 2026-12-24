"use client";

import { motion } from "motion/react";

const MOST = 4;
const bounce = { type: "spring", stiffness: 420, damping: 18 } as const;

/** A small steel dabba. It grows one box for every dish, and the lid rides on top. */
export function Tiffin({ boxes, handle = "#1d1410" }: { boxes: number; handle?: string }) {
  const shown = Math.min(MOST, boxes);
  return (
    <svg viewBox="0 0 64 80" aria-hidden="true" className="size-full overflow-visible">
      <defs>
        <linearGradient id="tiffin-steel">
          <stop offset="0" stopColor="#9fadb2" />
          <stop offset=".16" stopColor="#f4f7f8" />
          <stop offset=".4" stopColor="#c6d0d4" />
          <stop offset=".62" stopColor="#fbfcfc" />
          <stop offset=".84" stopColor="#cbd4d7" />
          <stop offset="1" stopColor="#8f9ea3" />
        </linearGradient>
      </defs>
      {Array.from({ length: shown }, (_, i) => (
        <motion.g key={i} initial={{ y: -26, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={bounce}>
          <path d={`M10 ${66 - i * 13}H54V${74 - i * 13}Q54 ${78 - i * 13} 50 ${78 - i * 13}H14Q10 ${78 - i * 13} 10 ${74 - i * 13}Z`} fill="url(#tiffin-steel)" />
          <rect x="7.5" y={64.5 - i * 13} width="49" height="3.4" rx="1.7" fill="url(#tiffin-steel)" stroke="#7f8e93" strokeWidth=".7" />
        </motion.g>
      ))}
      <motion.g initial={false} animate={{ y: -shown * 13 }} transition={{ ...bounce, delay: 0.05 }}>
        <path d="M10 77Q12 66.5 32 66.5T54 77Z" fill="url(#tiffin-steel)" stroke="#7f8e93" strokeWidth=".7" />
        <path d="M23 67C23 56 41 56 41 67" fill="none" stroke={handle} strokeWidth="4.4" strokeLinecap="round" />
      </motion.g>
    </svg>
  );
}
