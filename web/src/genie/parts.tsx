"use client";

import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useState } from "react";
import { auth } from "@/auth/client";
import { FoodArt } from "@/food/food-art";
import { getOrders } from "@/order/api";
import { clock, momentOf, useLive, useServerNow } from "@/order/live";
import { Scooter } from "@/order/scooter";
import { SlideToOrder } from "@/order/slide";
import { STATUS } from "@/order/words";
import { ChoiceIcon } from "./account";
import type { Card, ChatBill, GenieMessage, Language, Question, Said, Step } from "./api";

const pop = { type: "spring", stiffness: 420, damping: 28 } as const;

const DOING: Record<string, string> = {
  search_restaurants: "Looking through the kitchens",
  get_menu: "Reading the menu",
  add_to_cart: "Into the dabba",
  preview_order: "Checking the bill",
  place_order: "Ordering",
  track_order: "Looking for your order",
  cancel_order: "Cancelling",
  start_cooking: "Telling the kitchen",
  hold_order: "Stopping the kitchen",
  go_on: "Telling the kitchen",
  empty_cart: "Emptying the dabba",
  change_profile: "Writing it down",
};

/** What Genie really did, one line for each tool. Tap a line to see exactly what was asked. */
export function Steps({ steps, cost }: { steps: Step[]; cost?: GenieMessage["metadata"] }) {
  return (
    <ul aria-label="What Genie did" className="space-y-0.5 font-display text-sm text-white/70">
      {steps.map((step, i) => (
        <motion.li key={i} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }}>
          <details className="group">
            <summary className="focus-ring flex min-h-7 cursor-pointer list-none items-center gap-2 rounded-lg [&::-webkit-details-marker]:hidden">
              <Tick state={step.state} />
              <span className="min-w-0 truncate">{step.state === "running" ? `${DOING[step.tool] ?? step.tool}…` : step.label}</span>
            </summary>
            <pre className="my-1 ml-6 overflow-x-auto rounded-xl bg-white/10 px-3 py-2 font-mono text-xs leading-relaxed whitespace-pre-wrap text-white/85">
              {step.tool} · {step.ms} ms{"\n"}
              {JSON.stringify(step.input, null, 1)}
              {cost?.model && i === steps.length - 1 && `\n${cost.model} · ${cost.calls} calls · ${(cost.milliseconds / 1000).toFixed(1)} s`}
            </pre>
          </details>
        </motion.li>
      ))}
    </ul>
  );
}

function Tick({ state }: { state: Step["state"] }) {
  if (state === "running") {
    return <motion.span className="m-1 size-2.5 shrink-0 rounded-full bg-[#ffc72c]" animate={{ scale: [1, 1.7, 1] }} transition={{ duration: 0.8, repeat: Infinity }} />;
  }
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4.5 shrink-0">
      <circle cx="10" cy="10" r="9" fill={state === "done" ? "#1d9a4b" : "#b3231a"} />
      <motion.path d={state === "done" ? "M5.5 10.5L9 14L15 7" : "M6.5 6.5L13.5 13.5M13.5 6.5L6.5 13.5"} stroke="#fff" strokeWidth="2.4" fill="none" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} />
    </svg>
  );
}

function Chillies({ spice }: { spice: number }) {
  if (!spice) return null;
  return (
    <span className="inline-flex" role="img" aria-label={`Spice ${spice} of 5`}>
      {Array.from({ length: spice }, (_, i) => (
        <svg key={i} viewBox="-10 -6 22 12" aria-hidden="true" className="-ml-0.5 h-3 w-4.5 first:ml-0">
          <path d="M-7 0C-3-5 5-4 10 1C4 1-2 5-7 0Z" fill="#d9261c" />
          <path d="M-7 0C-9-1-9-3-10-4" stroke="#2f7d32" strokeWidth="2" fill="none" strokeLinecap="round" />
        </svg>
      ))}
    </span>
  );
}

/** One tap puts a dish into the dabba and brings the bill. The first one is Genie's own choice. */
export function Dishes({ cards, uid, onSay, live }: { cards: Card[]; uid: string; onSay: (said: Said, shown: string) => void; live: boolean }) {
  return (
    <ul className="space-y-2">
      {cards.map((d, i) => (
        <motion.li key={d.dish_id} initial={{ opacity: 0, y: 24, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...pop, delay: i * 0.08 }}>
          <button
            type="button"
            disabled={!live}
            onClick={() => onSay({ dish_id: d.dish_id }, d.name)}
            className="focus-ring group relative flex w-full cursor-pointer items-center gap-3 rounded-3xl bg-[#fffdf8] p-2.5 pr-3 text-left font-display text-coal transition-transform active:scale-[.98] disabled:cursor-default disabled:opacity-75"
          >
            <span className="relative block size-18 shrink-0 drop-shadow-[2px_4px_0_#0003] transition-transform group-hover:rotate-12 group-disabled:rotate-0">
              <FoodArt food={d.food} uid={`${uid}-${d.dish_id}`} />
            </span>
            <span className="min-w-0 flex-1">
              {i === 0 && cards.length > 1 && !d.misses.length && <span className="mb-0.5 block w-fit rounded-full bg-[#ffc72c] px-2 text-xs leading-5 font-bold">Genie&apos;s pick</span>}
              <span className="block text-lg leading-tight font-bold text-balance">{d.name}</span>
              <span className="block truncate text-sm text-coal/70">{d.restaurant}</span>
              <span className="mt-0.5 flex items-center gap-2 text-sm font-semibold tabular-nums">
                {d.minutes} min <Chillies spice={d.spice} />
              </span>
            </span>
            <span className="flex shrink-0 flex-col items-end gap-1.5">
              <span className="text-xl leading-none font-bold tabular-nums">₹{d.price}</span>
              {live && <span aria-hidden="true" className="grid size-9 place-items-center rounded-full bg-coal pb-0.5 text-2xl leading-none text-white">+</span>}
            </span>
          </button>
        </motion.li>
      ))}
    </ul>
  );
}

/** Nothing is ordered before the scooter is home, or the person says yes. */
export function Bill({ bill, uid, live, busy, onSay }: { bill: ChatBill; uid: string; live: boolean; busy: boolean; onSay: (said: Said, shown: string) => void }) {
  const more = bill.difference;
  return (
    <motion.div initial={{ y: 40, opacity: 0, rotate: 2 }} animate={{ y: 0, opacity: live ? 1 : 0.6, rotate: 0 }} transition={pop} className="ticket p-4 text-coal">
      <p className="font-display text-lg leading-tight font-bold">{bill.restaurant}</p>
      <ul className="mt-2 space-y-1.5">
        {bill.lines.map((line) => (
          <li key={line.dish_id} className="flex items-center gap-2.5 font-display leading-tight font-semibold">
            <span className="block size-10 shrink-0">
              <FoodArt food={line.food} uid={`${uid}-${line.dish_id}`} />
            </span>
            <span className="min-w-0 flex-1">
              {line.quantity > 1 && <span className="mr-1 rounded-md bg-coal px-1.5 text-white">{line.quantity}×</span>}
              {line.name}
            </span>
            <span className="tabular-nums">₹{line.line_total}</span>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex items-end justify-between border-t-2 border-dashed border-coal/25 pt-3 font-display">
        <p className="text-4xl leading-none font-bold tabular-nums">₹{bill.total}</p>
        <p className="text-xl leading-none font-bold tabular-nums">{bill.minutes} min</p>
      </div>
      {more !== null && more !== 0 && <p className="mt-1 font-display font-semibold">{more > 0 ? `₹${more} more to pay` : `₹${-more} comes back to you`}</p>}
      {bill.warnings.map((w) => (
        <p key={w} className="mt-2 rounded-xl bg-[#ffe3b0] px-3 py-1.5 font-display font-semibold">{w}</p>
      ))}
      {live && (
        <div className="mt-3">
          <SlideToOrder key={bill.confirmation_id} words="Slide to order" busy={busy} disabled={false} onOrder={() => onSay({ answer: true, question: bill.confirmation_id }, "Yes")} />
        </div>
      )}
    </motion.div>
  );
}

const NO_YES: Record<Language, [string, string]> = { en: ["No", "Yes"], hinglish: ["Nahi", "Haan"], hi: ["नहीं", "हाँ"] };

export function Ask({ ask, uid, live, language, onSay }: { ask: Question; language: Language; uid: string; live: boolean; onSay: (said: Said, shown: string) => void }) {
  const [no, yes] = NO_YES[language];
  const button = "focus-ring min-h-13 cursor-pointer rounded-2xl px-4 font-display text-lg leading-tight font-semibold transition-transform active:scale-[.97] disabled:cursor-default disabled:opacity-60";
  return (
    <div>
      <p className="font-display text-2xl leading-tight font-bold text-balance text-white">{ask.question}</p>
      {ask.yes ? (
        live && (
          <div className="mt-3 grid grid-cols-2 gap-2">
            <button type="button" onClick={() => onSay({ answer: false, question: ask.yes! }, no)} className={`${button} border-2 border-white/60 text-white`}>{no}</button>
            <button type="button" onClick={() => onSay({ answer: true, question: ask.yes! }, yes)} className={`${button} bg-[#ffc72c] text-coal`}>{yes}</button>
          </div>
        )
      ) : (
        <div className="mt-3 grid grid-cols-2 gap-2">
          {ask.options.map((o, i) => (
            <motion.button
              key={o.text}
              type="button"
              disabled={!live}
              onClick={() => onSay(o.change ? { change: o.change } : { text: o.text }, o.text)}
              initial={{ scale: 0.7, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ ...pop, delay: i * 0.07 }}
              className={`${button} flex items-center gap-2.5 bg-[#fffdf8] py-2 text-left text-coal`}
            >
              {o.food && (
                <span className="block size-12 shrink-0">
                  <FoodArt food={o.food} uid={`${uid}-ask-${i}`} />
                </span>
              )}
              {o.change && <ChoiceIcon choice={o.change} />}
              {o.text}
            </motion.button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Moves by itself while the food is on its way, also in an old message. */
export function OrderCard({ orderId }: { orderId: string }) {
  const id = auth.useSession().data?.user.id;
  const { orders, track } = useLive();
  const live = orders.find((o) => o.id === orderId);
  const { data } = useQuery({ queryKey: ["orders", id], enabled: !!id && !live, queryFn: getOrders, staleTime: 5000 });
  const order = live ?? data?.find((o) => o.id === orderId);
  const now = useServerNow(!!live);
  const [picked, setPicked] = useState(false);
  if (!order) return null;
  const moment = live ? momentOf(live, now) : null;
  const status = moment?.status ?? order.status;
  const cancelled = status === "CANCELLED";
  const placed = status === "PLACED" && moment;
  return (
    <motion.button
      type="button"
      onClick={() => {
        setPicked(true);
        track(order.id);
      }}
      aria-label={`Track your order from ${order.restaurant.name}: ${STATUS[status]}`}
      initial={{ scale: 0.85, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      whileTap={{ scale: 0.97 }}
      transition={pop}
      className={`focus-ring flex w-full cursor-pointer items-center gap-3 overflow-hidden rounded-3xl p-4 text-left font-display text-white ${cancelled ? "bg-white/15" : "bg-[#0f6b32]"}`}
    >
      <motion.svg viewBox="0 0 90 70" aria-hidden="true" className={`w-16 shrink-0 ${cancelled ? "grayscale" : ""}`} initial={picked ? false : { x: -120 }} animate={{ x: 0 }} transition={{ type: "spring", stiffness: 60, damping: 13, delay: 0.15 }}>
        <Scooter line="#fffdf8" />
      </motion.svg>
      <span className="min-w-0 flex-1">
        <span className={`block leading-none font-bold ${cancelled ? "text-lg" : "text-2xl"}`}>{cancelled ? "Cancelled, paid back" : STATUS[status]}</span>
        <span className="mt-1 block truncate font-semibold text-white/80">
          {placed ? `${clock(moment.secondsToChange)} to change it` : order.restaurant.name}
        </span>
      </span>
      <span className="shrink-0 text-right text-2xl leading-none font-bold tabular-nums">
        {cancelled ? `₹${order.refunded}` : moment?.minutesLeft ? `${moment.minutesLeft} min` : `₹${order.total}`}
      </span>
    </motion.button>
  );
}
