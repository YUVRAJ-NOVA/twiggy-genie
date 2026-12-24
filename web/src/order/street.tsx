"use client";

import { motion } from "motion/react";
import type { Moment } from "./live";
import { Scooter } from "./scooter";

/** The way from the kitchen to the door. The gate is down while the kitchen waits. */
export function Street({ moment, held }: { moment: Moment; held: boolean }) {
  const { status, done } = moment;
  const cooking = status === "ACCEPTED" || status === "PREPARING";
  const home = status === "DELIVERED";
  const off = status === "CANCELLED";
  const waiting = status === "PLACED";
  // The scooter waits next to the kitchen, rides, and stops at the door.
  const x = home ? 236 : status === "OUT_FOR_DELIVERY" ? 84 + done * 152 : 84;
  return (
    <svg viewBox="0 0 400 190" aria-hidden="true" className={`block w-full ${off ? "grayscale" : ""}`}>
      <rect width="400" height="190" fill={home ? "#a9e0d0" : "#ffc72c"} />
      <path d="M0 132C70 104 130 118 200 124S330 106 400 126V190H0Z" fill={home ? "#7fc6b2" : "#f0a500"} />
      <rect y="146" width="400" height="44" fill="#1d1410" />
      <path d="M0 168H400" stroke="#ffc72c" strokeWidth="4" strokeDasharray="22 18" />

      {/* kitchen */}
      <g>
        <rect x="16" y="66" width="82" height="80" rx="4" fill="#fffdf8" stroke="#1d1410" strokeWidth="4" />
        <rect x="30" y="98" width="34" height="26" rx="3" fill={cooking ? "#ff9a26" : "#1d1410"} stroke="#1d1410" strokeWidth="3" />
        <rect x="72" y="102" width="17" height="44" fill="#1d1410" />
        {[0, 1, 2, 3, 4].map((i) => (
          <path key={i} d={`M${10 + i * 19} 62H${29 + i * 19}V78A9.5 9.5 0 0 1 ${10 + i * 19} 78Z`} fill={i % 2 ? "#fffdf8" : "#d9261c"} stroke="#1d1410" strokeWidth="3" />
        ))}
        {cooking &&
          [0, 1, 2].map((i) => (
            <motion.path
              key={i}
              d={`M${36 + i * 11} 58C${30 + i * 11} 48 ${42 + i * 11} 42 ${36 + i * 11} 30`}
              fill="none"
              stroke="#fffdf8"
              strokeWidth="5"
              strokeLinecap="round"
              animate={{ y: [4, -10], opacity: [0, 1, 0] }}
              transition={{ duration: 1.6, repeat: Infinity, delay: i * 0.4 }}
            />
          ))}
      </g>

      {/* home */}
      <g>
        <path d="M318 96L352 64L386 96V146H318Z" fill={home ? "#fff4c9" : "#fffdf8"} stroke="#1d1410" strokeWidth="4" />
        <path d="M308 100L352 58L396 100" fill="none" stroke="#d9261c" strokeWidth="10" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="343" y="112" width="19" height="34" rx="2" fill="#1d1410" />
        {home && <path d="M352 88C346 80 336 88 352 100C368 88 358 80 352 88Z" fill="#d9261c" />}
      </g>

      {/* gate */}
      {waiting && (
        <g>
          <rect x="172" y="98" width="9" height="54" rx="2" fill="#1d1410" />
          <motion.g initial={false} animate={{ rotate: held ? 0 : -62 }} style={{ transformOrigin: "176px 106px" }} transition={{ type: "spring", stiffness: 130, damping: 11 }}>
            <rect x="170" y="100" width="104" height="12" rx="6" fill="#fffdf8" stroke="#1d1410" strokeWidth="3" />
            {[0, 1, 2].map((i) => (
              <rect key={i} x={188 + i * 28} y="101.5" width="14" height="9" fill="#d9261c" />
            ))}
          </motion.g>
          <circle cx="176.500" cy="94" r="7" fill={held ? "#d9261c" : "#12803c"} stroke="#1d1410" strokeWidth="3" />
        </g>
      )}

      {!off && (
        <motion.g initial={{ x }} animate={{ x }} transition={{ duration: 0.6, ease: "linear" }}>
          <motion.g animate={status === "OUT_FOR_DELIVERY" ? { y: [0, -2, 0] } : { y: 0 }} transition={{ duration: 0.35, repeat: status === "OUT_FOR_DELIVERY" ? Infinity : 0 }}>
            <svg y="104" width="78" height="61" viewBox="0 0 90 70">
              <Scooter />
            </svg>
          </motion.g>
        </motion.g>
      )}
    </svg>
  );
}
