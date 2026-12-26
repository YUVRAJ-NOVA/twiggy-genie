"use client";

import { motion } from "motion/react";
import type { Choice } from "./api";
import { Chilli, Star } from "./shop";

export const SIZE_LABEL: Record<NonNullable<Choice["size"]>, string> = {
  regular: "Regular",
  large: "Large",
  combo: "Combo",
  special: "Special",
};

/** Every size this kitchen makes. The data gives sizes no order, so each one shows its own price. */
export function SizeCards({
  choices,
  picked,
  onPick,
}: {
  choices: Choice[];
  picked?: string;
  onPick: (dish: Choice) => void;
}) {
  return (
    <ul className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(6.1rem,1fr))] gap-2">
      {choices.map((c) => {
        const on = c.id === picked;
        const label = c.size ? SIZE_LABEL[c.size] : "Standard";
        return (
          <li key={c.id}>
            <motion.button
              type="button"
              aria-pressed={picked === undefined ? undefined : on}
              aria-label={`${c.name}, ${label}, ${c.price} rupees, spice ${c.spice} of 5, rated ${c.rating}`}
              onClick={() => onPick(c)}
              whileTap={{ scale: 0.95 }}
              className={`focus-ring w-full cursor-pointer rounded-2xl border-2 px-2.5 py-2 text-left font-display leading-tight transition-colors ${
                on ? "border-coal bg-[#ffc72c] [--star:#1d1410]" : "border-[#d8d2c8] bg-white hover:border-coal"
              }`}
            >
              <span className="block text-[.95rem] font-semibold">{label}</span>
              <span className="block text-xl font-bold tabular-nums">₹{c.price}</span>
              <span className="mt-0.5 flex items-center gap-2 text-sm font-semibold tabular-nums">
                <Star>{c.rating.toFixed(1)}</Star>
                <Chilli>{c.spice}</Chilli>
              </span>
            </motion.button>
          </li>
        );
      })}
    </ul>
  );
}
