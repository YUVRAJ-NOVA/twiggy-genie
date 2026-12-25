"use client";

import { motion } from "motion/react";
import { MagicLamp } from "./lamp";
import { useGenie } from "./store";

/** Always within reach, on every page. Next to a cart or an order it shrinks to a coin. */
export function GenieBar() {
  const setOpen = useGenie((s) => s.setOpen);
  return (
    <motion.button
      type="button"
      onClick={() => setOpen(true)}
      aria-label="Ask Genie"
      whileTap={{ scale: 0.95 }}
      whileHover={{ y: -3 }}
      transition={{ type: "spring", stiffness: 380, damping: 20 }}
      className="genie-bar dock-bar focus-ring"
    >
      <span className="-mt-3 block h-13 w-14 shrink-0">
        <MagicLamp />
      </span>
      <span aria-hidden="true" className="genie-words text-left">
        <span className="block text-xl leading-none whitespace-nowrap">Ask Genie</span>
        <span className="block text-sm font-semibold whitespace-nowrap text-white/75">Bolo, kya khaoge?</span>
      </span>
    </motion.button>
  );
}
