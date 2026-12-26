"use client";

import { motion } from "motion/react";

/** A plug that waits in front of its socket, and goes in when the app is connected. */
export function Cable({ connected }: { connected: boolean }) {
  return (
    <svg viewBox="0 -16 320 118" aria-hidden className="mt-4 w-full max-w-80 overflow-visible">
      <motion.g initial={false} animate={{ x: connected ? 44 : [0, 10, 0] }} transition={connected ? { type: "spring", stiffness: 320, damping: 16 } : { duration: 1.8, repeat: Infinity, ease: "easeInOut" }}>
        <path d="M-220 62H-10C40 62 40 45 92 45" fill="none" stroke="#1d1a17" strokeWidth="9" strokeLinecap="round" />
        <path d="M152 33h26M152 57h26" stroke="#8d857a" strokeWidth="7" strokeLinecap="round" />
        <rect x="92" y="18" width="62" height="54" rx="16" fill="#e23b2e" />
        <path d="M108 32v26M120 32v26" stroke="#fff" strokeOpacity=".55" strokeWidth="5" strokeLinecap="round" />
      </motion.g>
      <g>
        <path d="M262 45h300" stroke="#1d1a17" strokeWidth="9" />
        <rect x="198" y="12" width="68" height="66" rx="20" fill="#1d1a17" />
        <circle cx="246" cy="45" r="7" fill={connected ? "#ffc72c" : "#5d564d"} />
        <path d="M198 33h12M198 57h12" stroke="#000" strokeWidth="9" strokeLinecap="round" />
      </g>
      {connected && (
        <motion.path
          d="M196 4l-8-14M214 0v-14M180 14l-14-8M196 86l-8 14M180 76l-14 8"
          stroke="#ffc72c"
          strokeWidth="6"
          strokeLinecap="round"
          initial={{ pathLength: 0, opacity: 1 }}
          animate={{ pathLength: 1, opacity: 0 }}
          transition={{ duration: 0.8, delay: 0.15 }}
        />
      )}
    </svg>
  );
}
