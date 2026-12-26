"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Refused } from "@/account/api";
import { useProfile } from "@/account/profile-keeper";
import { BigButton, Field, Problem } from "@/account/sheet";
import { WhatIEat } from "@/account/sign-in";
import { auth } from "@/auth/client";
import { Amount } from "@/cart/panel";
import { Tiffin } from "@/cart/tiffin";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL } from "@/kitchen/api";
import { AllergenPicker, DietPicker } from "@/kitchen/dock";
import { DietMark, Lid } from "@/kitchen/icons";
import { useTaste } from "@/kitchen/store";
import { Street } from "@/order/street";
import { choose, getInvitation, getParty, joinAsGuest, joinAsMe, liveAt, readParty, sayDone, type Choice, type PartyView } from "./api";
import { Face } from "./face";

const keyOf = (code: string) => ["party", code];
const isNo = (e: unknown, ...status: number[]) => e instanceof Refused && status.includes(e.status);

/** The page behind a shared link. Nobody needs an account for it. */
export function Join({ code }: { code: string }) {
  const party = useQuery({
    queryKey: keyOf(code),
    queryFn: () => getParty(code),
    staleTime: Infinity,
    retry: (count, e) => !isNo(e, 401, 410, 422) && count < 2,
  });
  if (party.data) return <Inside code={code} party={party.data} />;
  if (party.isPending) return <Waiting />;
  if (isNo(party.error, 401, 410)) return <Door code={code} />;
  if (isNo(party.error, 422)) return <Over />;
  return (
    <Middle>
      <button type="button" onClick={() => party.refetch()} className="focus-ring min-h-11 cursor-pointer font-display text-xl font-semibold underline underline-offset-4">
        The kitchen is not answering. Try again
      </button>
    </Middle>
  );
}

const Middle = ({ children }: { children: React.ReactNode }) => <div className="mx-auto grid min-h-dvh max-w-md content-center justify-items-center gap-4 px-6 text-center">{children}</div>;

function Waiting() {
  return (
    <Middle>
      <motion.span className="block w-28" animate={{ y: [0, -12, 0] }} transition={{ duration: 0.9, repeat: Infinity }}>
        <Tiffin boxes={3} />
      </motion.span>
    </Middle>
  );
}

function Over() {
  return (
    <Middle>
      <span className="block w-28 grayscale">
        <Tiffin boxes={1} />
      </span>
      <h1 className="font-modak text-5xl leading-none">This dabba is closed</h1>
      <Mine />
    </Middle>
  );
}

const Mine = () => (
  <Link href="/" className="focus-ring grid min-h-13 place-items-center rounded-full bg-coal px-7 font-display text-lg font-semibold text-white">
    Order something myself
  </Link>
);

// ---------- the door ----------

function Door({ code }: { code: string }) {
  const client = useQueryClient();
  const invitation = useQuery({ queryKey: ["invitation", code], queryFn: () => getInvitation(code), retry: (count, e) => !isNo(e, 410, 422) && count < 2 });
  const session = auth.useSession();
  const { data: profile } = useProfile();
  const { diet, avoid } = useTaste();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [asking, setAsking] = useState<string | null>(null);
  const user = session.data?.user;

  if (invitation.isPending || session.isPending) return <Waiting />;
  if (!invitation.data) return <Over />;
  const { host_name, restaurant } = invitation.data;

  async function come(name: string) {
    setBusy(true);
    setProblem("");
    try {
      if (user) await joinAsMe(code, name);
      else await joinAsGuest(code, name, diet, avoid);
      await client.fetchQuery({ queryKey: keyOf(code), queryFn: () => getParty(code), staleTime: 0 });
    } catch (e) {
      setProblem(e instanceof Refused ? e.message : "That did not work. Try again.");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col justify-end gap-6 px-3 pt-10 sm:justify-center sm:pb-10">
      <motion.div className="grid justify-items-center px-3 text-center" initial={{ y: 30, opacity: 0 }} animate={{ y: 0, opacity: 1 }}>
        <span className="block w-24">
          <Tiffin boxes={3} />
        </span>
        <h1 className="mt-4 font-modak text-5xl leading-none text-balance">{host_name}’s dabba</h1>
        <p className="mt-2 font-display text-xl font-semibold">{restaurant ? `from ${restaurant}` : "Add your own dish"}</p>
      </motion.div>
      <motion.form
        className="ticket space-y-4 px-5 pt-6"
        initial={{ y: 200 }}
        animate={{ y: 0 }}
        transition={{ type: "spring", stiffness: 220, damping: 24 }}
        onSubmit={(e) => {
          e.preventDefault();
          const name = String(new FormData(e.currentTarget).get("name")).trim();
          if (user && !profile?.allergens) setAsking(name);
          else void come(name);
        }}
      >
        <Field label="Your name" name="name" autoComplete="given-name" maxLength={24} pattern=".*\S.*" title="Your name" defaultValue={user?.name.trim().split(/\s+/)[0]} />
        {!user && (
          <>
            <div>
              <p className="font-display font-semibold">I eat</p>
              <div className="-mx-2 mt-1 *:w-full">
                <DietPicker />
              </div>
            </div>
            <div>
              <p className="font-display font-semibold">Never serve me</p>
              <div className="-mx-3 mt-1 *:w-full">
                <AllergenPicker />
              </div>
            </div>
          </>
        )}
        <Problem>{problem}</Problem>
        <BigButton type="submit" busy={busy}>
          {busy ? "One moment…" : user || avoid.length ? "Show me the menu" : "No allergies, show me the menu"}
        </BigButton>
        <p className="text-center text-sm text-coal/70">{host_name} sees your name and your dishes, not your allergies.</p>
      </motion.form>
      {asking !== null && (
        <WhatIEat
          onDone={() => {
            const name = asking;
            setAsking(null);
            void come(name);
          }}
        />
      )}
    </div>
  );
}

// ---------- at the party ----------

/** Listens for what the others do. An older picture must not overwrite a newer tap. */
function useParty(code: string) {
  const client = useQueryClient();
  const sending = useRef(0);
  const line = useRef<Promise<unknown>>(Promise.resolve());
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let live: EventSource | undefined;
    let again: ReturnType<typeof setTimeout>;
    const connect = () => {
      if (document.hidden || live) return;
      const fresh = (live = new EventSource(liveAt(code)));
      fresh.onmessage = (e: MessageEvent<string>) => sending.current === 0 && client.setQueryData(keyOf(code), readParty(e.data));
      fresh.onerror = () => {
        if (fresh.readyState !== EventSource.CLOSED) return;
        live = undefined;
        // Perhaps the host has closed it, or asked this friend to leave.
        void client.invalidateQueries({ queryKey: keyOf(code) });
        again = setTimeout(connect, 5000);
      };
    };
    const look = () => {
      if (!document.hidden) return connect();
      live?.close();
      live = undefined;
    };
    connect();
    document.addEventListener("visibilitychange", look);
    return () => {
      clearTimeout(again);
      live?.close();
      document.removeEventListener("visibilitychange", look);
    };
  }, [code, client]);

  function send(guess: (now: PartyView) => PartyView, what: () => Promise<PartyView>) {
    setProblem("");
    client.setQueryData<PartyView>(keyOf(code), (now) => now && guess(now));
    sending.current += 1;
    line.current = line.current.then(async () => {
      let answer: PartyView | undefined;
      try {
        answer = await what();
      } catch (e) {
        setProblem(e instanceof Refused ? e.message : "That did not work. Check your internet.");
      }
      sending.current -= 1;
      if (sending.current > 0) return;
      if (answer) client.setQueryData(keyOf(code), answer);
      else void client.invalidateQueries({ queryKey: keyOf(code) });
    });
  }

  return {
    problem,
    put: (me: string, dish: Choice, quantity: number) =>
      send(
        (now) => {
          const old = now.plates.find((p) => p.who === me && p.dish_id === dish.id);
          const plate = { who: me, dish_id: dish.id, name: dish.name, food: dish.food, price: dish.price, quantity };
          const plates = old ? now.plates.map((p) => (p === old ? plate : p)) : [...now.plates, plate];
          return { ...now, plates: plates.filter((p) => p.quantity > 0), people: now.people.map((p) => (p.you ? { ...p, done: false } : p)) };
        },
        () => choose(code, dish.id, quantity),
      ),
    done: (done: boolean) => send((now) => ({ ...now, people: now.people.map((p) => (p.you ? { ...p, done } : p)) }), () => sayDone(code, done)),
  };
}

function Inside({ code, party }: { code: string; party: PartyView }) {
  const { put, done, problem } = useParty(code);
  const [forAll, setForAll] = useState(false);
  const me = party.people.find((p) => p.you);
  if (!me?.id) return <Over />;
  if (party.order) return <Ordered party={party} me={me.id} order={party.order} />;
  if (!party.is_open) return <Over />;

  const id = me.id;
  const mine = party.plates.filter((p) => p.who === id);
  const sum = mine.reduce((all, p) => all + p.price * p.quantity, 0);
  const count = mine.reduce((all, p) => all + p.quantity, 0);
  const good = party.menu.filter((d) => d.good_for_all);
  const shown = forAll && good.length ? good : party.menu;

  return (
    <div className="mx-auto max-w-5xl px-4 pt-6 pb-40">
      <Title party={party} />
      <div className="mt-6 lg:grid lg:grid-cols-[1fr_20rem] lg:items-start lg:gap-10">
        <section aria-label="Menu">
          {party.busy && <p className="mb-4 rounded-2xl bg-coal px-4 py-3 font-display text-lg font-semibold text-white">{party.host_name} is changing the order. One moment.</p>}
          {!party.restaurant && <p className="rounded-2xl bg-white px-4 py-3 font-display text-lg font-semibold">{party.host_name} is choosing a restaurant.</p>}
          {good.length > 0 && (
            <button
              type="button"
              aria-pressed={forAll}
              onClick={() => setForAll(!forAll)}
              className={`focus-ring mb-4 min-h-11 cursor-pointer rounded-full border-2 border-coal px-4 font-display text-lg font-semibold ${forAll ? "bg-coal text-white" : "bg-white/50"}`}
            >
              Good for sharing
            </button>
          )}
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {shown.map((dish) => (
              <Dish key={dish.id} dish={dish} quantity={mine.find((p) => p.dish_id === dish.id)?.quantity ?? 0} busy={party.busy} onChange={(quantity) => put(id, dish, quantity)} />
            ))}
          </ul>
          {party.not_for_you.length > 0 && <NotForMe party={party} />}
        </section>
        <section aria-label="Everyone's dishes" className="mt-8 rounded-3xl bg-white/45 p-4 lg:sticky lg:top-6 lg:mt-0">
          <Plates party={party} me={id} />
        </section>
      </div>

      <div className="fixed inset-x-0 bottom-0 z-10 bg-coal text-white">
        <div className="mx-auto max-w-5xl px-4 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
          {problem && (
            <div className="mb-3">
              <Problem>{problem}</Problem>
            </div>
          )}
          <div className="flex items-center gap-4 font-display">
            <p aria-live="polite" className="flex-1 leading-none">
              <span className="block text-3xl font-bold tabular-nums">₹{sum}</span>
              <span className="mt-1 block font-semibold text-white/75">{count === 1 ? "1 dish" : `${count} dishes`}</span>
            </p>
            <button
              type="button"
              aria-pressed={me.done}
              disabled={count === 0}
              onClick={() => done(!me.done)}
              className={`focus-ring min-h-13 cursor-pointer rounded-full px-7 text-lg font-bold transition-transform active:scale-[.97] disabled:cursor-default disabled:bg-white/20 disabled:text-white ${me.done ? "bg-[#12803c] text-white" : "bg-[#ffc72c] text-coal"}`}
            >
              {count === 0 ? "Pick a dish" : me.done ? `${party.host_name} knows ✓` : "I am ready"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function Title({ party }: { party: PartyView }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="font-modak text-5xl leading-none text-balance sm:text-6xl">{party.host_name}’s dabba</h1>
        {party.restaurant && <p className="mt-1.5 font-display text-xl font-semibold">from {party.restaurant}</p>}
      </div>
      <ul className="flex -space-x-2">
        <AnimatePresence initial={false}>
          {party.people.map((p) => (
            <motion.li key={p.id} layout initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }} title={p.name}>
              <Face name={p.name} id={p.id} done={p.done} />
              <span className="sr-only">
                {p.name}
                {p.done && ", ready"}
              </span>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
    </header>
  );
}

function Dish({ dish, quantity, busy, onChange }: { dish: Choice; quantity: number; busy: boolean; onChange: (quantity: number) => void }) {
  return (
    <li className={`flex flex-col items-center rounded-3xl p-3 text-center font-display transition-colors ${quantity ? "bg-white" : "bg-white/45"}`}>
      <motion.span className="relative block size-24 drop-shadow-[3px_6px_0_#0002]" animate={{ scale: quantity ? 1.06 : 1 }} transition={{ type: "spring", stiffness: 400, damping: 14 }}>
        <FoodArt food={dish.food} uid={`menu-${dish.id}`} />
        <span className="absolute -right-1 bottom-0 size-6">
          <DietMark of={dish.veg_type === "egg" ? "eggetarian" : dish.veg_type} />
        </span>
      </motion.span>
      <span className="mt-2 text-lg leading-tight font-bold text-balance">{dish.name}</span>
      <span className="mt-auto pt-1 pb-2 font-semibold tabular-nums">₹{dish.price}</span>
      {quantity ? (
        <Amount name={dish.name} quantity={quantity} onChange={onChange} />
      ) : (
        <button type="button" disabled={busy} onClick={() => onChange(1)} aria-label={`Add ${dish.name}`} className="focus-ring min-h-11 w-28 cursor-pointer rounded-full bg-coal font-semibold text-white active:scale-95 disabled:opacity-50">
          Add
        </button>
      )}
    </li>
  );
}

function NotForMe({ party }: { party: PartyView }) {
  return (
    <div className="mt-8">
      <h2 className="font-display text-xl font-bold">Not safe for you</h2>
      <ul className="no-scrollbar mt-2 flex gap-3 overflow-x-auto">
        {party.not_for_you.map((d) => (
          <li key={d.food} className="w-24 shrink-0 text-center font-display text-sm leading-tight font-semibold text-coal/75">
            <span className="mx-auto block size-16">
              <Lid />
            </span>
            <span className="mt-1 line-clamp-2">{d.name}</span>
            <span className="text-[#8f150c]">{d.allergens.length ? d.allergens.map((a) => ALLERGEN_LABEL[a]).join(", ") : "Not your diet"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Plates({ party, me }: { party: PartyView; me: string }) {
  return (
    <ul className="space-y-4">
      {party.people.map((p) => {
        const plates = party.plates.filter((x) => x.who === p.id);
        const sum = plates.reduce((all, x) => all + x.price * x.quantity, 0);
        return (
          <li key={p.id} className="font-display">
            <p className="flex items-center gap-2 text-lg font-bold">
              <Face name={p.name} id={p.id} small />
              <span className="min-w-0 flex-1 truncate">{p.id === me ? "You" : p.name}</span>
              {sum > 0 && <span className="tabular-nums">₹{sum}</span>}
            </p>
            <ul className="mt-1 ml-8 font-medium">
              {plates.map((x, i) => (
                <li key={x.dish_id ?? i} className="flex gap-2">
                  <span className="font-bold tabular-nums">{x.quantity}×</span> {x.name}
                </li>
              ))}
              {plates.length === 0 && <li className="text-coal/65">Choosing…</li>}
            </ul>
          </li>
        );
      })}
    </ul>
  );
}

const STATUS = {
  PLACED: "Ordered!",
  ACCEPTED: "Accepted!",
  PREPARING: "Cooking now",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "It is here!",
  CANCELLED: "Cancelled",
} as const;

function Ordered({ party, me, order }: { party: PartyView; me: string; order: NonNullable<PartyView["order"]> }) {
  const share = party.plates.filter((p) => p.who === me).reduce((all, p) => all + p.price * p.quantity, 0);
  return (
    <div className="mx-auto max-w-md px-3 py-8">
      <div className="ticket px-5">
        <div className="-mx-5 overflow-hidden rounded-t-[1.25rem]">
          <Street moment={{ status: order.status, secondsToChange: 0, minutesLeft: order.minutes_left, done: 0.5 }} held={false} />
        </div>
        <div className="mt-4 flex items-end justify-between gap-3">
          <h1 aria-live="polite" className="font-modak text-4xl leading-none">{STATUS[order.status]}</h1>
          {order.minutes_left > 0 && <p className="font-display text-3xl leading-none font-bold tabular-nums">{order.minutes_left} min</p>}
        </div>
        <p className="mt-1.5 font-display text-lg font-semibold">
          {party.host_name}’s dabba from {party.restaurant}
        </p>
        <div className="my-4 border-y-2 border-dashed border-[#d8d2c8] py-4">
          <Plates party={party} me={me} />
        </div>
        {share > 0 && order.status !== "CANCELLED" && (
          <p className="flex items-baseline justify-between font-display text-xl font-bold">
            Your part <span className="text-4xl leading-none tabular-nums">₹{share}</span>
          </p>
        )}
      </div>
      <div className="mt-6 grid justify-items-center">
        <Mine />
      </div>
    </div>
  );
}
