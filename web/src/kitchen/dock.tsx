"use client";

import { motion } from "motion/react";
import { useId } from "react";
import { useChoices } from "@/account/choices";
import { DabbaBar } from "@/cart/bar";
import { GenieBar } from "@/genie/bar";
import { OrderBar } from "@/order/bar";
import { ALLERGEN_LABEL, ALLERGENS, DIET_LABEL, DIETS } from "./api";
import { AllergenIcon, DietMark } from "./icons";
import { useTaste } from "./store";

export function DietPicker() {
  const diet = useTaste((s) => s.diet);
  const { chooseDiet } = useChoices();
  const id = useId();
  return (
    <fieldset className="flex min-w-0">
      <legend className="sr-only">I eat</legend>
      {DIETS.map((d) => (
        <label key={d} className="dock-item relative flex-1 flex-row gap-1.5 sm:w-16 sm:flex-col sm:gap-0.5">
          <input
            type="radio"
            name={id}
            checked={diet === d}
            onChange={() => chooseDiet(d)}
            className="peer absolute inset-0 cursor-pointer opacity-0"
          />
          {diet === d && (
            <motion.span layoutId={id} className="absolute inset-0 rounded-2xl bg-[#e9efec]" transition={{ type: "spring", stiffness: 500, damping: 34 }} />
          )}
          <span className="relative size-5 sm:size-7 sm:p-0.5"><DietMark of={d} /></span>
          <span className="relative">{DIET_LABEL[d]}</span>
        </label>
      ))}
    </fieldset>
  );
}

export function AllergenPicker() {
  const avoid = useTaste((s) => s.avoid);
  const { toggleAllergen } = useChoices();
  return (
    <fieldset className="flex min-w-0">
      <legend className="sr-only">Never serve me</legend>
      {ALLERGENS.map((a) => {
        const banned = avoid.includes(a);
        return (
          <motion.button
            key={a}
            type="button"
            aria-pressed={banned}
            aria-label={`No ${ALLERGEN_LABEL[a].toLowerCase()}`}
            onClick={() => {
              toggleAllergen(a);
              navigator.vibrate?.(12);
            }}
            whileTap={{ scale: 0.86 }}
            className={`dock-item focus-ring flex-1 cursor-pointer sm:w-15 ${banned ? "text-[#b3231a]" : ""}`}
          >
            <motion.span
              className="relative block size-7"
              animate={banned ? { rotate: [0, -16, 14, -8, 0], scale: 0.86 } : { rotate: 0, scale: 1 }}
              transition={{ duration: 0.4 }}
            >
              <AllergenIcon of={a} />
              <svg viewBox="0 0 40 40" className="absolute -inset-1.5" aria-hidden="true">
                <motion.path
                  d="M8 8L32 32"
                  stroke="#fff"
                  strokeWidth="8"
                  strokeLinecap="round"
                  initial={false}
                  animate={{ pathLength: banned ? 1 : 0, opacity: banned ? 1 : 0 }}
                />
                <motion.path
                  d="M8 8L32 32"
                  stroke="#d9261c"
                  strokeWidth="4.4"
                  strokeLinecap="round"
                  initial={false}
                  animate={{ pathLength: banned ? 1 : 0, opacity: banned ? 1 : 0 }}
                />
              </svg>
            </motion.span>
            <span className={banned ? "line-through decoration-2" : ""}>{ALLERGEN_LABEL[a]}</span>
          </motion.button>
        );
      })}
    </fieldset>
  );
}

/** Always within thumb reach: what this person eats, what must never reach the plate, and the cart. */
export function Dock() {
  return (
    <div className="dock pointer-events-none fixed inset-x-0 bottom-0 z-20 flex flex-col items-center justify-center gap-2 p-2 *:pointer-events-auto sm:bottom-3 xl:flex-row-reverse xl:items-stretch">
      <div className="dock-bars flex w-full max-w-md justify-center gap-2 xl:w-auto xl:max-w-none">
        <OrderBar />
        <DabbaBar />
        <GenieBar />
      </div>
      <div className="dock-card flex w-full max-w-md flex-col gap-1 rounded-3xl bg-white p-1.5 text-coal shadow-[0_6px_24px_#0004] sm:w-auto sm:max-w-none sm:flex-row sm:gap-3 sm:px-3">
        <DietPicker />
        <span className="hidden w-px bg-[#dde3e0] sm:block" />
        <AllergenPicker />
      </div>
    </div>
  );
}
