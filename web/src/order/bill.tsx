"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { saveProfile } from "@/account/api";
import { Card } from "@/account/card";
import { BigButton, Field, Problem, Sheet } from "@/account/sheet";
import { auth } from "@/auth/client";
import { allSent, useCartUi } from "@/cart/use-cart";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL } from "@/kitchen/api";
import { getBill, placeOrder, whyNot, type Bill, type Order } from "./api";
import { Scooter } from "./scooter";
import { clock, momentOf, useLive, useServerNow } from "./live";
import { SlideToOrder } from "./slide";

const CHANGED = "Something changed. This is the new bill.";

/** Shows what will be ordered. Nothing is ordered before the scooter is home. */
export function BillSheet({ onClose }: { onClose: () => void }) {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const setOpen = useCartUi((s) => s.setOpen);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [tries, setTries] = useState(0);
  const closed = useRef(false);
  const [order, setOrder] = useState<Order | null>(null);
  const { data: bill, error, refetch } = useQuery({
    queryKey: ["bill", id],
    queryFn: async () => {
      await allSent();
      return getBill();
    },
    staleTime: Infinity,
    gcTime: 0,
    retry: (count, e) => !whyNot(e) && count < 1,
  });

  // The cart shows what is wrong with it, so go back there.
  const refused = whyNot(error);
  useEffect(() => {
    if (!refused) return;
    client.invalidateQueries({ queryKey: ["cart"] });
    onClose();
  }, [refused, client, onClose]);

  async function send(approved: boolean) {
    if (!bill) return;
    setBusy(true);
    setNote("");
    let answered = false;
    try {
      const placed = await placeOrder(bill, approved);
      answered = true;
      setOrder(placed);
      useLive.getState().update(placed);
      client.invalidateQueries({ queryKey: ["cart"] });
      client.invalidateQueries({ queryKey: ["orders"] });
    } catch (e) {
      const no = whyNot(e);
      if (no?.reason === "ask_again") {
        answered = true;
        setAsking(true);
      } else if (no) {
        setNote(CHANGED);
        await refetch();
      } else setNote("The kitchen did not answer. Nothing was ordered twice. Try again.");
    } finally {
      setBusy(false);
      setTries((n) => n + 1);
      if (closed.current && !answered) onClose();
    }
  }

  // Closed while the order is on its way: stay until the answer is here, so it is never missed.
  function close() {
    closed.current = true;
    if (!busy) onClose();
  }

  if (order) {
    return (
      <Done
        order={order}
        onClose={() => {
          onClose();
          setOpen(false);
        }}
      />
    );
  }
  return (
    <>
      <Sheet label="Bill" onClose={close}>
        {bill ? (
          <Paper key={bill.confirmation_id} bill={bill} note={note} busy={busy} tries={tries} onSend={() => void send(false)} onOld={() => void refetch()} />
        ) : (
          <div className="grid h-80 place-content-center font-modak text-3xl">{error ? <Problem>The kitchen is not answering.</Problem> : "Bill…"}</div>
        )}
      </Sheet>
      {asking && bill && (
        <Card
          title="Are you sure?"
          picture={<Pile bill={bill} />}
          yes={`Yes, order for ₹${bill.total}`}
          no="No, go back"
          careful
          onClose={() => {
            setAsking(false);
            if (closed.current) onClose();
          }}
          onYes={() => send(true)}
        >
          {bill.ask_again.map((q) => (
            <p key={q.reason}>{q.detail}</p>
          ))}
        </Card>
      )}
    </>
  );
}

function Paper({ bill, note, busy, tries, onSend, onOld }: { bill: Bill; note: string; busy: boolean; tries: number; onSend: () => void; onOld: () => void }) {
  const { diet, avoid } = bill.safety;
  const checked = [diet !== "nonveg" && `${DIET_LABEL[diet]} only`, ...avoid.map((a) => `No ${ALLERGEN_LABEL[a].toLowerCase()}`)].filter(Boolean);
  return (
    <div>
      <div className="flex items-center gap-3 pr-12">
        <h2 className="font-modak text-5xl leading-none">Bill</h2>
        <TimeLeft seconds={bill.seconds_left} onOver={onOld} />
      </div>
      <p className="mt-0.5 font-display text-lg font-semibold">{bill.restaurant.name}</p>
      <ul className="no-scrollbar mt-3 max-h-[26svh] space-y-1.5 overflow-y-auto border-y-2 border-dashed border-[#d8d2c8] py-3 font-display text-lg leading-tight">
        {bill.lines.map((l) => (
          <li key={l.dish_id} className="flex items-baseline gap-2">
            <span className="font-bold tabular-nums">{l.quantity}×</span>
            <span className="min-w-0 flex-1 font-medium">{l.name}</span>
            <span className="font-bold tabular-nums">₹{l.price * l.quantity}</span>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex items-end justify-between font-display">
        <p className="text-5xl leading-none font-bold tabular-nums">₹{bill.total}</p>
        <p className="text-2xl leading-none font-bold tabular-nums">{bill.minutes} min</p>
      </div>
      {bill.change && (
        <p className="mt-2.5 flex items-baseline justify-between font-display text-lg font-semibold tabular-nums">
          <span className="text-[#5f5a53]">₹{bill.change.paid} paid</span>
          <span className={bill.change.difference > 0 ? "text-[#a3190f]" : "text-[#0f6b32]"}>
            {bill.change.difference > 0 ? `₹${bill.change.difference} more to pay` : bill.change.difference < 0 ? `₹${-bill.change.difference} comes back` : "Nothing more to pay"}
          </span>
        </p>
      )}
      <Where bill={bill} />
      {checked.length > 0 && (
        <p className="mt-3 flex gap-2 font-semibold text-[#0f6b32]">
          <span aria-hidden="true">✓</span>
          {checked.join(" · ")}
        </p>
      )}
      {bill.ask_again.map((q) => (
        <p key={q.reason} className="mt-2 font-semibold text-[#a3190f]">{q.detail}</p>
      ))}
      <div className="mt-4 space-y-3">
        <Problem>{note}</Problem>
        <SlideToOrder key={tries} words={bill.change ? "Slide to change" : "Slide to order"} busy={busy} disabled={!bill.address} onOrder={onSend} />
      </div>
    </div>
  );
}

/** The address always comes from the profile. No restaurant text and no AI can put another one here. */
function Where({ bill }: { bill: Bill }) {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const [editing, setEditing] = useState(!bill.address);
  const [address, setAddress] = useState(bill.address ?? "");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  if (!editing) {
    return (
      <p className="mt-3 flex items-baseline justify-between gap-3 rounded-2xl bg-[#f1ece2] px-4 py-2.5">
        <span className="line-clamp-2 min-w-0 break-words">
          <b className="font-semibold">{bill.address}</b>, {bill.city}
        </span>
        <button type="button" onClick={() => setEditing(true)} className="focus-ring -my-2 min-h-11 cursor-pointer rounded font-display font-semibold underline underline-offset-4">
          Change
        </button>
      </p>
    );
  }
  return (
    <form
      className="mt-3 space-y-2"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setProblem("");
        try {
          client.setQueryData(["me", id], await saveProfile({ address: address.trim() }));
          // The address belongs to the bill, so there is a new one.
          await client.refetchQueries({ queryKey: ["bill"] });
        } catch {
          setProblem("Could not save this. Try again.");
          setBusy(false);
        }
      }}
    >
      <div className="flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <Field label={`Where in ${bill.city}?`} value={address} onChange={(e) => setAddress(e.target.value)} maxLength={300} pattern=".*\S.*" title="Flat, building, street" placeholder="Flat, building, street" autoComplete="street-address" />
        </div>
        <button type="submit" disabled={busy} className="focus-ring h-13 cursor-pointer rounded-2xl bg-[#ffc72c] px-5 font-display text-lg font-semibold disabled:opacity-60">
          Save
        </button>
      </div>
      <Problem>{problem}</Problem>
    </form>
  );
}

/** A bill is valid for a few minutes. Then a fresh one replaces it by itself. */
function TimeLeft({ seconds, onOver }: { seconds: number; onOver: () => void }) {
  const [end] = useState(() => Date.now() + seconds * 1000);
  const [left, setLeft] = useState(seconds);
  useEffect(() => {
    const timer = setInterval(() => {
      const now = Math.max(0, Math.round((end - Date.now()) / 1000));
      setLeft(now);
      if (now > 0) return;
      clearInterval(timer);
      onOver();
    }, 1000);
    return () => clearInterval(timer);
    // One clock for one bill.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [end]);
  return (
    <span role="timer" aria-label="This bill is valid for" className="relative grid size-12 place-items-center font-display text-sm font-bold tabular-nums">
      <svg viewBox="0 0 48 48" aria-hidden="true" className="absolute inset-0 -rotate-90">
        <circle cx="24" cy="24" r="21" fill="none" stroke="#e8e2d6" strokeWidth="5" />
        <circle cx="24" cy="24" r="21" fill="none" stroke={left < 60 ? "#d9261c" : "#f0a500"} strokeWidth="5" strokeLinecap="round" pathLength="1" strokeDasharray={`${left / seconds} 1`} className="transition-[stroke-dasharray] duration-1000 ease-linear" />
      </svg>
      <span className="relative">
        {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
      </span>
    </span>
  );
}

const pieces = (lines: Bill["lines"], most: number) => lines.flatMap((l) => Array<string>(l.quantity).fill(l.food)).slice(0, most);

/** The more is ordered, the higher it gets. */
function Pile({ bill }: { bill: Bill }) {
  return (
    <div className="relative h-40 overflow-hidden">
      {pieces(bill.lines, 14).map((food, i) => (
        <motion.span
          key={i}
          className="absolute size-16"
          style={{ left: `${3 + (i % 5) * 18.5 + (Math.floor(i / 5) % 2) * 6}%`, bottom: 4 + Math.floor(i / 5) * 40 }}
          initial={{ y: -220, rotate: i * 50 }}
          animate={{ y: 0, rotate: i * 50 + 40 }}
          transition={{ type: "spring", stiffness: 210, damping: 15, delay: i * 0.05 }}
        >
          <FoodArt food={food} uid={`pile-${i}`} />
        </motion.span>
      ))}
    </div>
  );
}

function Done({ order, onClose }: { order: Order; onClose: () => void }) {
  const last = order.payments.at(-1);
  const changed = last?.reason === "change" ? last.amount : 0;
  const track = useLive((s) => s.track);
  const left = momentOf(order, useServerNow(true)).secondsToChange;
  return (
    <Sheet label="Ordered" onClose={onClose}>
      <div aria-hidden="true" className="relative -mx-6 -mt-7 mb-5 h-44 overflow-hidden rounded-t-[1.25rem] bg-[#ffc72c]">
        {pieces(order.lines, 6).map((food, i, all) => (
          <motion.span
            key={i}
            className="absolute bottom-10 left-[calc(50%-2rem)] size-16"
            initial={{ y: 60, scale: 0 }}
            animate={{ x: (i - (all.length - 1) / 2) * 54, y: -34 - Math.sin(((i + 0.5) / all.length) * Math.PI) * 26, scale: 1, rotate: (i - 2.5) * 24 }}
            transition={{ type: "spring", stiffness: 190, damping: 12, delay: 0.15 + i * 0.05 }}
          >
            <FoodArt food={food} uid={`done-${i}`} />
          </motion.span>
        ))}
        <svg viewBox="0 0 400 40" preserveAspectRatio="none" className="absolute inset-x-0 bottom-0 h-10 w-full">
          <path d="M0 0H400V40H0Z" fill="#1d1410" />
          <path d="M0 20H400" stroke="#ffc72c" strokeWidth="3" strokeDasharray="22 18" />
        </svg>
        <motion.svg
          viewBox="0 0 90 70"
          className="absolute bottom-3 left-0 w-22"
          initial={{ x: -100 }}
          animate={{ x: 125 }}
          transition={{ type: "spring", stiffness: 60, damping: 14, delay: 0.5 }}
        >
          <Scooter />
        </motion.svg>
      </div>
      <h2 className="font-modak text-5xl leading-none">Done!</h2>
      <p className="mt-2 text-lg leading-snug">
        {changed < 0 && `₹${-changed} comes back to you. `}
        {changed > 0 && `₹${changed} more is paid. `}
        The kitchen starts in <b className="font-semibold tabular-nums">{clock(left)}</b>. Until then you can still change or cancel it.
      </p>
      <p className="mt-4 flex items-baseline justify-between border-y-2 border-dashed border-[#d8d2c8] py-3 font-display">
        <span className="text-xl font-bold tracking-wide">{order.id}</span>
        <span className="text-3xl font-bold tabular-nums">₹{order.total}</span>
      </p>
      <div className="mt-5">
        <BigButton
          onClick={() => {
            onClose();
            track(order.id);
          }}
        >
          Track it
        </BigButton>
      </div>
    </Sheet>
  );
}
