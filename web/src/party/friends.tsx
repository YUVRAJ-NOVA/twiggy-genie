"use client";

import { AnimatePresence, motion } from "motion/react";
import { useMemo, useState } from "react";
import { encode } from "uqr";
import { useNotice } from "@/account/notice";
import { auth } from "@/auth/client";
import { startParty, stopParty, takeOut, type Cart, type Party } from "@/cart/api";
import { useCartChange } from "@/cart/use-cart";
import { Face } from "./face";
import { hand } from "./share";

/** Everyone adds their own dishes to this dabba, checked against their own allergies. */
export function Friends({ cart }: { cart: Cart }) {
  const change = useCartChange();
  const tell = useNotice((s) => s.tell);
  const name = auth.useSession().data?.user.name.trim().split(/\s+/)[0] || "Your friend";
  const [busy, setBusy] = useState(false);

  async function run(what: Promise<Cart>) {
    setBusy(true);
    try {
      await change(what);
    } catch {
      tell({ text: "That did not work. Try again." });
    }
    setBusy(false);
  }

  if (cart.party) return <Open party={cart.party} busy={busy} run={run} />;
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => void run(startParty(name))}
      className="focus-ring mt-4 flex min-h-20 w-full cursor-pointer items-center gap-4 rounded-3xl bg-coal px-4 text-left font-display text-white transition-transform active:scale-[.98] disabled:opacity-60"
    >
      <span className="flex shrink-0 [&>*+*]:-ml-4">
        {["A", "R", "M"].map((n, i) => (
          <Face key={n} name={n} id={"adg"[i]} />
        ))}
      </span>
      <span className="text-xl leading-tight font-bold">Order with friends</span>
    </button>
  );
}

function Open({ party, busy, run }: { party: Party; busy: boolean; run: (what: Promise<Cart>) => Promise<void> }) {
  const url = `${window.location.origin}/join/${party.code}`;
  const [copied, setCopied] = useState(false);
  const invite = { title: "Twiggy Genie", text: `${party.host_name} is ordering food. Add yours:`, url };
  return (
    <section aria-label="Friends" className="mb-5 rounded-3xl bg-coal p-4 font-display text-white">
      <div className="flex items-center gap-4">
        <a href={url} target="_blank" rel="noreferrer" aria-label="Open the link" className="focus-ring block size-24 shrink-0 rounded-xl bg-white p-1.5 text-coal">
          <QrCode text={url} />
        </a>
        <div className="min-w-0 flex-1 space-y-2">
          <button
            type="button"
            onClick={async () => {
              setCopied((await hand(invite)) === "copied");
              setTimeout(() => setCopied(false), 2500);
            }}
            className="focus-ring min-h-11 w-full cursor-pointer rounded-full bg-[#ffc72c] px-2 text-base font-bold whitespace-nowrap text-coal active:scale-[.97] min-[360px]:px-4 min-[360px]:text-lg"
          >
            {copied ? "Copied ✓" : "Share the link"}
          </button>
          <a
            href={`https://wa.me/?text=${encodeURIComponent(`${invite.text} ${url}`)}`}
            target="_blank"
            rel="noreferrer"
            className="focus-ring grid min-h-11 w-full place-items-center rounded-full bg-[#12803c] px-4 text-lg font-bold"
          >
            WhatsApp
          </a>
        </div>
      </div>
      <ul className="mt-3 space-y-1 empty:hidden">
        <AnimatePresence initial={false}>
          {party.friends.map((f) => (
            <motion.li key={f.id} layout initial={{ x: -40, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 80, opacity: 0 }} className="flex items-center gap-3">
              <Face name={f.name} id={f.id} done={f.done} />
              <span className="min-w-0 flex-1 truncate text-lg font-semibold">{f.name}</span>
              <span className={f.done ? "font-semibold text-[#7fd6a0]" : "text-white/65"}>{f.done ? "Ready" : "Choosing…"}</span>
              <button type="button" disabled={busy} onClick={() => void run(takeOut(f.id))} aria-label={`Remove ${f.name} and their dishes`} className="focus-ring grid size-11 cursor-pointer place-items-center rounded-full text-2xl leading-none text-white/70 hover:bg-white/12">
                ×
              </button>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
      <button type="button" disabled={busy} onClick={() => void run(stopParty())} className="focus-ring mx-auto mt-2 block min-h-11 cursor-pointer rounded-xl px-3 font-semibold text-white/75 underline underline-offset-4">
        Close the link
      </button>
    </section>
  );
}

/** For friends in the same room. */
function QrCode({ text }: { text: string }) {
  const { path, size } = useMemo(() => {
    const { data, size } = encode(text, { border: 0 });
    return { size, path: data.flatMap((row, y) => row.map((on, x) => (on ? `M${x} ${y}h1v1h-1z` : ""))).join("") };
  }, [text]);
  return (
    <svg viewBox={`0 0 ${size} ${size}`} aria-hidden="true" shapeRendering="crispEdges" className="size-full">
      <path d={path} fill="currentColor" />
    </svg>
  );
}
