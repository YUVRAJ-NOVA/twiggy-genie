"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useState } from "react";
import { useQuestion } from "@/account/choices";
import { BigButton, Problem, Sheet } from "@/account/sheet";
import { auth } from "@/auth/client";
import { useCartUi } from "@/cart/use-cart";
import { getOrders, goOn, holdOrder, whyNot, type Order, type Status } from "./api";
import { clock, momentOf, useLive, useServerNow } from "./live";
import { Street } from "./street";

const TITLE: Record<Status, string> = {
  PLACED: "Order placed!",
  ACCEPTED: "Accepted!",
  PREPARING: "Cooking now",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "It is here!",
  CANCELLED: "Cancelled",
};
const STEPS: Status[] = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

/** Opens for the order that `useLive.track` names, wherever the person is. */
export function Tracker() {
  const { orders, tracking, track } = useLive();
  const id = auth.useSession().data?.user.id;
  const live = orders.find((o) => o.id === tracking);
  // An older order is not on the live line any more.
  const { data: old } = useQuery({ queryKey: ["orders", id], enabled: !!id && !!tracking && !live, queryFn: getOrders, staleTime: 5000 });
  const order = live ?? old?.find((o) => o.id === tracking);
  if (!order) return null;
  return (
    <Sheet label={`Order ${order.id}`} onClose={() => track(null)}>
      <Track order={order} others={orders.filter((o) => o.id !== order.id && o.status !== "CANCELLED")} />
    </Sheet>
  );
}

function Track({ order, others }: { order: Order; others: Order[] }) {
  const now = useServerNow(order.status !== "CANCELLED");
  const moment = momentOf(order, now);
  const { status, secondsToChange, minutesLeft } = moment;
  const held = order.on_hold && status === "PLACED";
  const step = STEPS.indexOf(status);
  const track = useLive((s) => s.track);

  return (
    <>
      <div className="-mx-6 -mt-7 overflow-hidden rounded-t-[1.25rem]">
        <Street moment={moment} held={held} />
      </div>
      {step >= 0 && (
        <div aria-hidden="true" className="mt-4 flex gap-1.5">
          {STEPS.slice(1).map((s, i) => (
            <span key={s} className="h-2 flex-1 overflow-hidden rounded-full bg-[#e8e2d6]">
              <motion.span
                className="block h-full bg-[#12803c]"
                initial={false}
                animate={{ width: `${(step > i ? 1 : step === i ? moment.done : 0) * 100}%` }}
                transition={{ duration: 0.5, ease: "linear" }}
              />
            </span>
          ))}
        </div>
      )}
      <div className="mt-3 flex items-end justify-between gap-3">
        <h2 aria-live="polite" className="font-modak text-[1.8rem] leading-none sm:text-4xl">{held ? "On hold!" : TITLE[status]}</h2>
        {status === "PLACED" ? (
          <p className={`shrink-0 font-display text-3xl leading-none font-bold whitespace-nowrap tabular-nums ${secondsToChange < 60 ? "text-[#b3231a]" : ""}`}>{clock(secondsToChange)}</p>
        ) : (
          minutesLeft > 0 && status !== "CANCELLED" && <p className="shrink-0 font-display text-3xl leading-none font-bold whitespace-nowrap tabular-nums">{minutesLeft} min</p>
        )}
      </div>
      <p className="mt-1.5 text-lg leading-snug">
        {held && "The kitchen waits for you. Then it starts with your order as it is."}
        {status === "PLACED" && !held && "The kitchen starts when the time is up. Until then you can change your mind."}
        {status === "ACCEPTED" && "Last chance to cancel."}
      </p>

      {order.warnings.length > 0 && (
        <div className="mt-3">
          <Problem>{order.warnings.join(" ")}</Problem>
        </div>
      )}

      <ul className="no-scrollbar mt-3 max-h-[18svh] space-y-1 overflow-y-auto border-y-2 border-dashed border-[#d8d2c8] py-3 font-display text-lg leading-tight">
        {order.lines.map((l) => (
          <li key={l.dish_id} className="flex gap-2">
            <span className="font-bold tabular-nums">{l.quantity}×</span>
            <span className="min-w-0 flex-1 font-medium">{l.name}</span>
            <span className="font-bold tabular-nums">₹{l.price * l.quantity}</span>
          </li>
        ))}
      </ul>
      <Money order={order} />
      <Actions order={order} status={status} held={held} />

      {others.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2 font-display font-semibold">
          {others.map((o) => (
            <button key={o.id} type="button" onClick={() => track(o.id)} className="focus-ring min-h-11 cursor-pointer rounded-full bg-[#f1ece2] px-4">
              {o.restaurant.name}
            </button>
          ))}
        </div>
      )}
      <p className="mt-3 text-center text-sm text-coal/65">
        {order.id} · {order.seconds_per_minute < 60 && status !== "DELIVERED" && status !== "CANCELLED" ? `demo clock, 1 min = ${order.seconds_per_minute} sec · ` : ""}no real money
      </p>
    </>
  );
}

/** What was paid and what came back. */
function Money({ order }: { order: Order }) {
  const words = { order: "Paid", change: "Change", cancel: "Cancelled" };
  const total = order.payments.reduce((sum, p) => sum + p.amount, 0);
  return (
    <div className="mt-3 font-display">
      {order.payments.length > 1 && (
        <ul className="mb-1.5 space-y-0.5 text-[#5f5a53]">
          {order.payments.map((p) => (
            <li key={p.at} className="flex justify-between font-medium tabular-nums">
              <span>
                {words[p.reason]}
                {p.by !== "website" && ` by ${p.by}`}
              </span>
              <span className={p.amount < 0 ? "font-semibold text-[#0f6b32]" : ""}>
                {p.amount < 0 ? `₹${-p.amount} back` : `₹${p.amount}`}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="flex items-end justify-between">
        <span className="min-w-0 truncate pr-3 text-lg font-semibold">{order.restaurant.name}</span>
        <span className="text-4xl leading-none font-bold tabular-nums">₹{total}</span>
      </p>
    </div>
  );
}

function Actions({ order, status, held }: { order: Order; status: Status; held: boolean }) {
  const client = useQueryClient();
  const ask = useQuestion((s) => s.ask);
  const { update, track } = useLive();
  const setOpen = useCartUi((s) => s.setOpen);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  if (status !== "PLACED" && status !== "ACCEPTED") return null;

  async function run(act: () => Promise<Order>, then?: () => void) {
    setBusy(true);
    setProblem("");
    try {
      update(await act());
      await client.invalidateQueries({ queryKey: ["cart"] });
      then?.();
    } catch (e) {
      const no = whyNot(e);
      if (no?.order) update(no.order);
      if (no?.reason === "cart_not_empty") ask({ about: "hold_order", order });
      else setProblem(no?.detail ?? "That did not work. Try again.");
    } finally {
      setBusy(false);
    }
  }
  const toDabba = () => {
    track(null);
    setOpen(true);
  };
  const quiet = "focus-ring min-h-12 flex-1 cursor-pointer rounded-full border-2 px-3 font-display text-lg font-semibold disabled:opacity-60";

  return (
    <div className="mt-4 space-y-2">
      <Problem>{problem}</Problem>
      {status === "PLACED" && (
        <BigButton busy={busy} onClick={() => (held ? toDabba() : void run(() => holdOrder(order.id), toDabba))}>
          {busy ? "One moment…" : held ? "Choose dishes" : "Hold and change"}
        </BigButton>
      )}
      <div className="flex gap-2">
        <button type="button" disabled={busy} onClick={() => ask({ about: "cancel_order", order })} className={`${quiet} border-[#b3231a] text-[#b3231a]`}>
          Cancel
        </button>
        {status === "PLACED" && (
          <button type="button" disabled={busy} onClick={() => void run(() => goOn(order.id, !held))} className={`${quiet} border-coal`}>
            {held ? "Keep it" : "Start cooking"}
          </button>
        )}
      </div>
    </div>
  );
}
