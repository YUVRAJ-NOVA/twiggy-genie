"use client";

import { AnimatePresence, motion } from "motion/react";
import { clock, momentOf, useLive, useServerNow } from "./live";
import { Scooter } from "./scooter";
import { STATUS } from "./words";

/** Next to the dock while an order is on its way. One tap opens the tracker. */
export function OrderBar() {
  const { orders, track } = useLive();
  const open = orders.filter((o) => o.status !== "CANCELLED");
  const now = useServerNow(open.length > 0);
  // The one that needs attention first: still open for changes, else the newest.
  const order = open.find((o) => momentOf(o, now).status === "PLACED") ?? open[0];
  const moment = order && momentOf(order, now);
  const placed = moment?.status === "PLACED";
  const riding = moment?.status === "OUT_FOR_DELIVERY";
  const big = !moment ? "" : placed ? clock(moment.secondsToChange) : moment.minutesLeft ? `${moment.minutesLeft} min` : "Aa gaya!";
  const small = !order || !moment ? "" : placed ? (order.on_hold ? "On hold" : "Change or cancel") : STATUS[moment.status];
  const warned = (order?.warnings.length ?? 0) > 0;
  return (
    <AnimatePresence>
      {order && moment && (
        <motion.button
          type="button"
          onClick={() => track(order.id)}
          aria-label={`Track your order from ${order.restaurant.name}: ${small}, ${big}`}
          initial={{ y: 60, opacity: 0, scale: 0.8 }}
          animate={{ y: 0, opacity: 1, scale: 1 }}
          exit={{ y: 60, opacity: 0, scale: 0.8 }}
          whileTap={{ scale: 0.96 }}
          transition={{ type: "spring", stiffness: 380, damping: 24 }}
          className={`dock-bar focus-ring ${warned || (placed && order.on_hold) ? "bg-[#b3231a]" : "bg-[#0f6b32]"}`}
        >
          <span className="relative block w-15 shrink-0 overflow-hidden">
            <motion.svg viewBox="0 0 90 70" className="block w-full" animate={riding ? { x: [-3, 3, -3], y: [0, -1.5, 0] } : { x: 0, y: 0 }} transition={{ duration: 0.8, repeat: riding ? Infinity : 0 }}>
              <Scooter line="#fffdf8" />
            </motion.svg>
          </span>
          <span className="min-w-0 text-left">
            <span className="block text-2xl leading-none whitespace-nowrap tabular-nums">{big}</span>
            <span className="block truncate text-sm font-semibold text-white/85">
              {small}
              {open.length > 1 && ` · +${open.length - 1}`}
            </span>
          </span>
        </motion.button>
      )}
    </AnimatePresence>
  );
}
