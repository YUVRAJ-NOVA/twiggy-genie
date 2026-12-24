"use client";

import { AnimatePresence, motion } from "motion/react";
import { FoodArt } from "@/food/food-art";
import { Tiffin } from "./tiffin";
import { useCart, useCartUi } from "./use-cart";

/** Sits with the dock and is only there when something is in the cart. */
export function DabbaBar() {
  const cart = useCart();
  const setOpen = useCartUi((s) => s.setOpen);
  const newest = cart?.lines.at(-1);
  const blocked = cart?.lines.some((l) => l.problems.length > 0);
  return (
    <AnimatePresence>
      {cart && newest && (
        <motion.button
          type="button"
          onClick={() => setOpen(true)}
          aria-label={`Open your dabba: ${cart.count} ${cart.count === 1 ? "dish" : "dishes"}, ${cart.total} rupees`}
          initial={{ y: 60, opacity: 0, scale: 0.8 }}
          animate={{ y: 0, opacity: 1, scale: 1 }}
          exit={{ y: 60, opacity: 0, scale: 0.8 }}
          whileTap={{ scale: 0.96 }}
          transition={{ type: "spring", stiffness: 380, damping: 24 }}
          className={`dabba-bar dock-bar focus-ring ${blocked ? "bg-[#b3231a]" : "bg-coal"}`}
        >
          <span className="relative -mt-7 block h-17 w-14 shrink-0">
            <Tiffin boxes={cart.lines.length} handle="#ffc72c" />
            <motion.span
              key={`${newest.dish_id} ${cart.lines.length}`}
              className="pointer-events-none absolute inset-x-1 top-0 aspect-square"
              initial={{ y: -90, scale: 1.7, opacity: 1 }}
              animate={{ y: 22, scale: 0.4, opacity: 0 }}
              transition={{ duration: 0.5, ease: "easeIn" }}
            >
              <FoodArt food={newest.food} uid="drop" />
            </motion.span>
          </span>
          <span className="min-w-0 text-left">
            {blocked ? (
              <span className="block text-lg leading-tight">Look here first</span>
            ) : (
              <>
                <span className="block text-2xl leading-none tabular-nums">₹{cart.total}</span>
                <span className="block truncate text-sm font-semibold text-white/75 tabular-nums">
                  {cart.changing ? "New dishes" : `${cart.count} ${cart.count === 1 ? "dish" : "dishes"} · ${cart.minutes} min`}
                </span>
              </>
            )}
          </span>
        </motion.button>
      )}
    </AnimatePresence>
  );
}
