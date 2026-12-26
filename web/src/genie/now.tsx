"use client";

import { motion } from "motion/react";
import { FoodArt } from "@/food/food-art";
import type { RightNow } from "./api";

type Sky = NonNullable<RightNow["sky"]> | "clock";

const PAINT: Record<Sky, { back: string; ink: string }> = {
  rain: { back: "#2f5f8f", ink: "#fffdf8" },
  hot: { back: "#ff9a26", ink: "#1d1410" },
  cold: { back: "#bfe0ea", ink: "#1d1410" },
  mild: { back: "#ffc72c", ink: "#1d1410" },
  clock: { back: "#ffc72c", ink: "#1d1410" },
};

/** One dish for this moment, with the reason. A tap shows the bill and orders nothing. */
export function ForNow({ now, onPick }: { now: RightNow; onPick: () => void }) {
  const sky = now.sky ?? "clock";
  const { back, ink } = PAINT[sky];
  return (
    <div className="mt-5 w-full">
      <motion.button
        type="button"
        onClick={onPick}
        initial={{ y: 40, scale: 0.92, opacity: 0 }}
        animate={{ y: 0, scale: 1, opacity: 1 }}
        transition={{ type: "spring", stiffness: 260, damping: 20, delay: 0.1 }}
        style={{ background: back, color: ink }}
        className="focus-ring relative flex w-full cursor-pointer items-center gap-4 overflow-hidden rounded-3xl p-4 text-left font-display active:scale-[.98]"
      >
        <Air sky={sky} />
        <span className="relative block size-28 shrink-0 drop-shadow-[3px_6px_0_#0003]">
          <FoodArt food={now.dish.food} uid="right-now" />
          {(sky === "rain" || sky === "cold") && <Steam />}
        </span>
        <span className="relative min-w-0 flex-1">
          <span className="block text-lg leading-tight font-semibold">{now.why}</span>
          <span className="mt-1 block text-3xl leading-[.95] font-bold text-balance">{now.dish.name.replace(/ \([^)]*\)$/, "")}</span>
          <span className="mt-2 inline-block rounded-full bg-[#1d1410] px-3 py-0.5 text-lg font-bold text-white tabular-nums">₹{now.dish.price}</span>
        </span>
      </motion.button>
      {now.sky && (
        <a href="https://open-meteo.com/" target="_blank" rel="noreferrer" className="focus-ring mt-1 ml-auto block w-fit rounded px-1 text-sm text-white/60 underline underline-offset-2">
          Weather by Open-Meteo
        </a>
      )}
    </div>
  );
}

/** What the air looks like behind the dish. */
function Air({ sky }: { sky: Sky }) {
  return (
    <svg viewBox="0 0 360 150" preserveAspectRatio="xMidYMid slice" aria-hidden="true" className="absolute inset-0 size-full">
      {sky === "rain" &&
        Array.from({ length: 22 }, (_, i) => (
          <motion.path
            key={i}
            d="M0 0l-7 22"
            stroke="#a9cdec"
            strokeOpacity=".35"
            strokeWidth="3"
            strokeLinecap="round"
            initial={{ x: (i * 53) % 372, y: -30 }}
            animate={{ x: ((i * 53) % 372) - 58, y: 170 }}
            transition={{ duration: 0.75 + (i % 4) * 0.12, delay: (i % 7) * -0.17, repeat: Infinity, ease: "linear" }}
          />
        ))}
      {sky === "hot" && (
        <motion.g style={{ x: 326, y: 20 }} animate={{ rotate: 360 }} transition={{ duration: 40, repeat: Infinity, ease: "linear" }}>
          <circle r="34" fill="#ffd95e" />
          {Array.from({ length: 12 }, (_, i) => (
            <path key={i} d="M44 0h18" stroke="#ffd95e" strokeWidth="7" strokeLinecap="round" transform={`rotate(${i * 30})`} />
          ))}
        </motion.g>
      )}
      {sky === "cold" &&
        [30, 70, 112].map((y, i) => (
          <motion.path
            key={y}
            d="M0 0c24-14 44 14 68 0s44 14 68 0"
            fill="none"
            stroke="#fff"
            strokeOpacity=".45"
            strokeWidth="6"
            strokeLinecap="round"
            initial={{ x: 200, y }}
            animate={{ x: [190, 240, 190] }}
            transition={{ duration: 5 + i, repeat: Infinity, ease: "easeInOut" }}
          />
        ))}
      {(sky === "clock" || sky === "mild") && (
        <g transform="translate(338 16)" fill="none" stroke="#eeb01a" strokeWidth="7" strokeLinecap="round">
          <circle r="46" />
          <path d="M0 0V-28" />
          <motion.path d="M0 0H20" animate={{ rotate: 360 }} style={{ originX: "0px", originY: "0px" }} transition={{ duration: 12, repeat: Infinity, ease: "linear" }} />
        </g>
      )}
    </svg>
  );
}

/** Hot food on a cold or wet day. */
function Steam() {
  return (
    <svg viewBox="0 0 100 60" aria-hidden="true" className="absolute inset-x-0 -top-5 w-full">
      {[30, 50, 70].map((x, i) => (
        <motion.path
          key={x}
          d={`M${x} 54c-9-9 9-15 0-24s9-14 0-22`}
          fill="none"
          stroke="#fff"
          strokeWidth="4.5"
          strokeLinecap="round"
          animate={{ y: [6, -6], opacity: [0, 0.85, 0] }}
          transition={{ duration: 2.2, delay: i * 0.5, repeat: Infinity }}
        />
      ))}
    </svg>
  );
}
