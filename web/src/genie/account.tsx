"use client";

import { motion } from "motion/react";
import { type ReactNode, useState } from "react";
import { KeyList } from "@/account/keys";
import { DeleteAccount, useSignOut } from "@/account/leave";
import { useProfile } from "@/account/profile-keeper";
import { ChangeList, NewPassword } from "@/account/safety";
import { Problem } from "@/account/sheet";
import { useSave } from "@/account/use-save";
import { auth } from "@/auth/client";
import { useCart } from "@/cart/use-cart";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, type Allergen, type Diet } from "@/kitchen/api";
import { AllergenIcon, DietMark } from "@/kitchen/icons";
import { OrderList } from "@/order/history";
import { Scooter } from "@/order/scooter";
import { Friends } from "@/party/friends";
import type { Choice, Form, Page, Rows, Said } from "./api";

type Say = (said: Said, shown: string) => void;
type Shared = { uid: string; live: boolean; onSay: Say };

const pop = { type: "spring", stiffness: 420, damping: 28 } as const;
const YELLOW = "focus-ring min-h-13 cursor-pointer rounded-2xl bg-[#ffc72c] px-5 font-display text-lg font-semibold text-coal transition-transform active:scale-[.97] disabled:cursor-default disabled:opacity-60";
const LINE = "focus-ring min-h-13 cursor-pointer rounded-2xl border-2 border-white/50 px-5 font-display text-lg font-semibold transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c]";

// ---------- small pictures ----------

function Pin() {
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true" className="size-full">
      <path d="M20 37C12 27 8 21 8 15A12 12 0 0 1 32 15C32 21 28 27 20 37Z" fill="#d9261c" />
      <circle cx="20" cy="15" r="5" fill="#fffdf8" />
    </svg>
  );
}

function Coin() {
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true" className="size-full">
      <circle cx="20" cy="20" r="17" fill="#ffc72c" stroke="#c07f0a" strokeWidth="3" />
      <path d="M13 11H27M13 17H27M14 11C24 11 24 23 14 23L23 31" fill="none" stroke="#7a4a00" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Plug() {
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true" className="size-full">
      <path d="M14 5V13M26 5V13" stroke="#b9b2a6" strokeWidth="4" strokeLinecap="round" />
      <path d="M8 13H32V19C32 26 27 30 20 30S8 26 8 19Z" fill="#d9261c" />
      <path d="M20 30V37" stroke="#1d1410" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

function Face() {
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true" className="size-full">
      <circle cx="20" cy="14" r="8" fill="#c98a5a" />
      <path d="M12 13C11 4 29 3 28 13C25 9 17 12 12 13Z" fill="#1d1410" />
      <path d="M5 37C6 27 12 24 20 24S34 27 35 37Z" fill="#0f6b32" />
    </svg>
  );
}

const Ride = () => (
  <svg viewBox="0 0 90 70" aria-hidden="true" className="size-full">
    <Scooter line="#1d1410" />
  </svg>
);

/** Struck through: kept away from this person. */
function Allergy({ of, away }: { of: Allergen; away: boolean }) {
  return (
    <span className="relative block size-full">
      <AllergenIcon of={of} />
      {away && (
        <svg viewBox="0 0 40 40" aria-hidden="true" className="absolute -inset-1">
          <motion.path d="M6 6L34 34" stroke="#d9261c" strokeWidth="4.5" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.35, delay: 0.2 }} />
        </svg>
      )}
    </span>
  );
}

export function ChoiceIcon({ choice }: { choice: Choice }) {
  const picture = choice.city ? (
    <Pin />
  ) : choice.diet ? (
    <DietMark of={choice.diet} />
  ) : choice.avoid?.[0] ? (
    <Allergy of={choice.avoid[0]} away />
  ) : choice.allow?.[0] ? (
    <Allergy of={choice.allow[0]} away={false} />
  ) : (
    <Coin />
  );
  return <span className="block size-9 shrink-0">{picture}</span>;
}

// ---------- what changes ----------

const NOTHING = "None";

function look({ what, from, to }: Rows["rows"][number]): { picture: ReactNode; from: string | null; to: string } {
  switch (what) {
    case "city":
      return { picture: <Pin />, from, to: to ?? NOTHING };
    case "address":
      return { picture: <Pin />, from: null, to: to ?? NOTHING };
    case "diet":
      return { picture: <DietMark of={to as Diet} />, from: from && DIET_LABEL[from as Diet], to: DIET_LABEL[to as Diet] };
    case "avoid":
      return { picture: <Allergy of={to as Allergen} away />, from: null, to: `No ${ALLERGEN_LABEL[to as Allergen].toLowerCase()}` };
    case "allow":
      return { picture: <Allergy of={from as Allergen} away={false} />, from: `No ${ALLERGEN_LABEL[from as Allergen].toLowerCase()}`, to: "Allowed" };
    case "budget":
      return { picture: <Coin />, from: from ?? "No limit", to: to ?? "No limit" };
  }
}

/** From what, to what. The tick comes only after the server has saved it. */
export function Changed({ rows, done }: Rows) {
  return (
    <ul className="space-y-2">
      {rows.map((row, i) => {
        const { picture, from, to } = look(row);
        return (
          <motion.li key={row.what + row.to + row.from} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ ...pop, delay: i * 0.08 }} className="flex items-center gap-3 rounded-3xl bg-[#fffdf8] p-3 pr-4 font-display text-coal">
            <span className="block size-11 shrink-0">{picture}</span>
            <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2.5 gap-y-1 text-xl leading-tight font-bold">
              {from && (
                <>
                  <span className={done ? "text-coal/45 line-through" : "text-coal/65"}>{from}</span>
                  <svg viewBox="0 0 24 14" role="img" aria-label="to" className="w-6 shrink-0">
                    <path d="M2 7H21M15 1.5L21 7L15 12.5" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </>
              )}
              <span className="min-w-0 break-words">{to}</span>
            </span>
            {done && (
              <motion.svg viewBox="0 0 20 20" role="img" aria-label="Saved" className="size-8 shrink-0" initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ ...pop, delay: 0.25 }}>
                <circle cx="10" cy="10" r="9" fill="#1d9a4b" />
                <motion.path d="M5.5 10.5L9 14L15 7" stroke="#fff" strokeWidth="2.4" fill="none" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.4 }} />
              </motion.svg>
            )}
          </motion.li>
        );
      })}
    </ul>
  );
}

// ---------- forms ----------

export function FormCard({ form, live, onSay }: Shared & { form: Form }) {
  return form.kind === "address" ? <AddressForm form={form} live={live} onSay={onSay} /> : <NameForm form={form} live={live} />;
}

const FIELD = "focus-ring block w-full resize-none rounded-3xl bg-white p-4 text-lg text-coal placeholder:text-coal/55 disabled:opacity-70";

/** The address goes to our own server. The AI is told only that there was a private message. */
function AddressForm({ form, live, onSay }: { form: Form; live: boolean; onSay: Say }) {
  const { data: profile } = useProfile();
  const { findMe, problem, busy } = useSave();
  const [typed, setTyped] = useState<string | null>(form.value || null);
  const [found, setFound] = useState(false);
  const text = typed ?? profile?.address ?? "";
  if (!live && !form.value) return null;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSay({ answer: true, question: form.id, edited: text.trim() }, "Save");
      }}
      className="space-y-2.5"
    >
      <p className="flex items-center gap-2 font-display text-lg font-semibold text-[#ffc72c]">
        <span className="block size-7"><Pin /></span>
        {form.city ?? profile?.city}
      </p>
      <textarea value={text} onChange={(e) => setTyped(e.target.value)} disabled={!live} rows={3} maxLength={300} aria-label="Address" autoComplete="street-address" placeholder="Flat, building, street" className={FIELD} />
      {live && (
        <div className="grid grid-cols-2 gap-2">
          <button type="button" disabled={busy || found} onClick={async () => setFound(await findMe())} className={LINE}>
            {found ? "Found you ✓" : "Find me"}
          </button>
          <button type="submit" disabled={!text.trim()} className={YELLOW}>Save</button>
        </div>
      )}
      <Problem>{problem}</Problem>
    </form>
  );
}

function NameForm({ form, live }: { form: Form; live: boolean }) {
  const { data: session, refetch } = auth.useSession();
  const [typed, setTyped] = useState<string | null>(form.value || null);
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const name = typed ?? session?.user.name ?? "";
  const now = saved || (!live && form.value === session?.user.name && form.value.split(/\s+/)[0]);
  if (now) {
    return (
      <motion.p initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={pop} className="origin-left font-modak text-5xl leading-none break-words text-[#ffc72c]">
        Hello, {now}!
      </motion.p>
    );
  }
  if (!live) return null;
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setProblem("");
        const { error } = await auth.updateUser({ name: name.trim() });
        setBusy(false);
        if (error) return setProblem("That did not work. Try again.");
        await refetch();
        setSaved(name.trim().split(/\s+/)[0]);
      }}
      className="space-y-2.5"
    >
      <input value={name} onChange={(e) => setTyped(e.target.value)} maxLength={60} aria-label="Your name" autoComplete="name" className={`${FIELD} font-display text-2xl font-bold`} />
      <button type="submit" disabled={busy || !name.trim()} className={`${YELLOW} w-full`}>Save</button>
      <Problem>{problem}</Problem>
    </form>
  );
}

// ---------- restaurants ----------

const FEW = 6;
/** Something that this kitchen is known for. */
const SIGN: Record<string, string> = {
  "South Indian": "masala-dosa",
  "North Indian": "dal-makhani",
  "Street Food": "pani-puri",
  Chinese: "veg-hakka-noodles",
  Biryani: "veg-dum-biryani",
  Healthy: "quinoa-salad",
  Desserts: "gulab-jamun",
  Seafood: "prawn-curry",
};

export function Restaurants({ places, uid, live, onSay }: Shared & { places: { name: string; cuisine: string; rating: number; dishes: number }[] }) {
  const [all, setAll] = useState(false);
  return (
    <div>
      <ul className="space-y-1.5">
        {(all ? places : places.slice(0, FEW)).map((p, i) => (
          <motion.li key={p.name} initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} transition={{ ...pop, delay: (i % FEW) * 0.05 }}>
            <button type="button" disabled={!live} onClick={() => onSay({ text: `What is good at ${p.name}?` }, `What is good at ${p.name}?`)} className="focus-ring flex min-h-16 w-full cursor-pointer items-center gap-3 rounded-3xl bg-[#fffdf8] px-3 py-2 text-left font-display text-coal transition-transform active:scale-[.98] disabled:cursor-default disabled:opacity-75">
              <span className="block size-12 shrink-0">{SIGN[p.cuisine] && <FoodArt food={SIGN[p.cuisine]} uid={`${uid}-place-${i}`} />}</span>
              <span className="min-w-0 flex-1 leading-tight">
                <span className="block truncate text-lg font-bold">{p.name}</span>
                <span className="block truncate text-coal/70">{p.cuisine} · {p.dishes} dishes for you</span>
              </span>
              <span className="shrink-0 rounded-xl bg-[#0f6b32] px-2 py-0.5 font-bold text-white tabular-nums">★ {p.rating.toFixed(1)}</span>
            </button>
          </motion.li>
        ))}
      </ul>
      {places.length > FEW && !all && (
        <button type="button" onClick={() => setAll(true)} className="focus-ring mt-1 min-h-11 cursor-pointer rounded-xl px-2 font-display font-semibold underline underline-offset-4">
          Show all {places.length}
        </button>
      )}
    </div>
  );
}

// ---------- pages ----------

export function PageCard({ page, live, onSay, uid }: Shared & { page: Page }) {
  const box = "rounded-3xl bg-white/8 p-4";
  const again = (id: string) => onSay({ again: id }, "The same again");
  switch (page) {
    case "me":
      return <AboutMe live={live} onSay={onSay} />;
    case "help":
      return <Help live={live} onSay={onSay} uid={uid} />;
    case "orders":
      return <OrderList onAgain={live ? again : undefined} />;
    case "assistants":
      return <div className={box}><KeyList /></div>;
    case "friends":
      return <WithFriends />;
    case "changes":
      return <div className={box}><ChangeList /></div>;
    default:
      return <Door to={page} />;
  }
}

function WithFriends() {
  const cart = useCart();
  return cart?.lines.length ? <Friends cart={cart} /> : null;
}

function AboutMe({ live, onSay }: { live: boolean; onSay: Say }) {
  const { data: session } = auth.useSession();
  const { data: me } = useProfile();
  if (!session || !me) return null;
  const rows: { picture: ReactNode; text: ReactNode; say: string }[] = [
    { picture: <Face />, text: session.user.name, say: "Change my name" },
    { picture: <Pin />, text: me.city, say: "Change my city" },
    { picture: <Ride />, text: me.address ?? "No address yet", say: "Change my address" },
    { picture: me.diet && <DietMark of={me.diet} />, text: me.diet && DIET_LABEL[me.diet], say: "Change my diet" },
    {
      picture: me.allergens?.[0] ? <Allergy of={me.allergens[0]} away /> : <AllergenIcon of="peanut" />,
      text: me.allergens?.length ? `No ${me.allergens.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(", ")}` : "No allergies",
      say: "Change my allergies",
    },
    { picture: <Coin />, text: me.budget ? `Up to ₹${me.budget}` : "No limit", say: "Change my budget" },
  ];
  return (
    <div>
      <ul className="overflow-hidden rounded-3xl bg-[#fffdf8] text-coal">
        {rows.map((row) => (
          <li key={row.say} className="border-b-2 border-dashed border-coal/12 last:border-0">
            <button type="button" disabled={!live} aria-label={`${row.say}. Now: ${typeof row.text === "string" ? row.text : ""}`} onClick={() => onSay({ text: row.say }, row.say)} className="focus-ring flex min-h-16 w-full cursor-pointer items-center gap-3.5 px-4 py-2 text-left font-display text-lg leading-tight font-bold transition-colors enabled:hover:bg-[#fff2cc] disabled:cursor-default">
              <span className="block size-10 shrink-0">{row.picture}</span>
              <span className="line-clamp-2 min-w-0 flex-1 break-words">{row.text}</span>
              {live && (
                <svg viewBox="0 0 24 24" aria-hidden="true" className="size-5 shrink-0 text-coal/45">
                  <path d="M4 20L5 15.5L16.5 4L20 7.5L8.5 19Z" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinejoin="round" />
                </svg>
              )}
            </button>
          </li>
        ))}
      </ul>
      <p className="mt-2 truncate px-1 font-display text-white/60">{session.user.email}</p>
    </div>
  );
}

function Help({ live, onSay, uid }: { live: boolean; onSay: Say; uid: string }) {
  const ideas: [ReactNode, string][] = [
    [<FoodArt key="f" food="veg-dum-biryani" uid={`${uid}-help`} />, "Something spicy under ₹300"],
    [<Ride key="r" />, "Where is my order?"],
    [<FoodArt key="a" food="masala-dosa" uid={`${uid}-again`} />, "Order the same again"],
    [<Coin key="c" />, "My orders and refunds"],
    [<Pin key="p" />, "Change my address"],
    [<Allergy key="l" of="peanut" away />, "Change my allergies"],
    [<Face key="m" />, "Show my profile"],
    [<Plug key="k" />, "Connect an assistant"],
  ];
  return (
    <ul className="grid grid-cols-2 gap-2">
      {ideas.map(([picture, text], i) => (
        <motion.li key={text} initial={{ scale: 0.7, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ ...pop, delay: i * 0.05 }}>
          <button type="button" disabled={!live} onClick={() => onSay({ text }, text)} className="focus-ring flex h-full min-h-32 w-full cursor-pointer flex-col justify-between gap-2 rounded-3xl bg-[#fffdf8] p-3.5 text-left font-display text-lg leading-tight font-bold text-coal transition-transform active:scale-[.97] disabled:cursor-default disabled:opacity-75">
            <span className="block size-13">{picture}</span>
            {text}
          </button>
        </motion.li>
      ))}
    </ul>
  );
}

/** What must not be typed in a chat has its own form, and what ends everything its own button. */
function Door({ to }: { to: "password" | "sign_out" | "delete_account" }) {
  const signOut = useSignOut();
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const words = { password: "Change my password", sign_out: "Sign out", delete_account: "Delete my account" }[to];
  return (
    <>
      <button type="button" onClick={() => (to === "sign_out" ? void signOut() : setOpen(true))} className={to === "delete_account" ? `${LINE} w-full border-[#ff8f82] text-[#ff8f82]` : `${YELLOW} w-full`}>
        {words}
      </button>
      {open && to === "password" && <NewPassword onClose={close} />}
      {open && to === "delete_account" && <DeleteAccount onClose={close} />}
    </>
  );
}
