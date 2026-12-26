"use client";

import { useState } from "react";
import type { Eater } from "@/cart/api";
import type { Order } from "@/order/api";
import { Face } from "./face";
import { hand } from "./share";

type Line = { dish_id: string; name: string; quantity: number; price: number; eater: Eater | null };
type Share = { id: string | null; name: string; lines: Line[]; sum: number };

/** What everyone chose and owes. The owner of the dabba comes first. */
export function sharesOf(lines: Line[]): Share[] {
  const shares: Share[] = [];
  for (const line of [...lines.filter((l) => !l.eater), ...lines.filter((l) => l.eater)]) {
    const id = line.eater?.id ?? null;
    let share = shares.find((s) => s.id === id);
    if (!share) shares.push((share = { id, name: line.eater?.name ?? "You", lines: [], sum: 0 }));
    share.lines.push(line);
    share.sum += line.price * line.quantity;
  }
  return shares;
}
const together = (lines: Line[]) => lines.some((l) => l.eater);

/** The lines of a bill. With friends, one part for each of them. */
export function ByPerson({ lines }: { lines: Line[] }) {
  const friends = together(lines);
  return sharesOf(lines).map((share) => (
    <li key={share.id}>
      {friends && (
        <p className="mt-1 flex items-center gap-2 text-base font-bold">
          <Face name={share.name} id={share.id} small />
          <span className="min-w-0 flex-1 truncate">{share.name}</span>
          <span className="tabular-nums">₹{share.sum}</span>
        </p>
      )}
      <ul className={friends ? "mt-1 mb-2 ml-8 space-y-1 text-base text-[#5f5a53]" : "space-y-1.5"}>
        {share.lines.map((l) => (
          <li key={l.dish_id} className="flex items-baseline gap-2">
            <span className="font-bold tabular-nums">{l.quantity}×</span>
            <span className="min-w-0 flex-1 font-medium">{l.name}</span>
            {!friends && <span className="font-bold tabular-nums">₹{l.price * l.quantity}</span>}
          </li>
        ))}
      </ul>
    </li>
  ));
}

/** Who pays what, in one line under the total. */
export function Split({ lines }: { lines: Line[] }) {
  if (!together(lines)) return null;
  return (
    <ul className="no-scrollbar mt-3 flex gap-2 overflow-x-auto">
      {sharesOf(lines).map((s) => (
        <li key={s.id} className="flex shrink-0 items-center gap-1.5 rounded-full bg-white/12 py-1 pr-3 pl-1 font-semibold tabular-nums">
          <Face name={s.name} id={s.id} small /> {s.name} ₹{s.sum}
        </li>
      ))}
    </ul>
  );
}

/** For the group chat, so nobody has to add it up. */
export function ShareTheSplit({ order }: { order: Order }) {
  const [copied, setCopied] = useState(false);
  if (!together(order.lines) || order.status === "CANCELLED") return null;
  const words = [`${order.restaurant.name}, ₹${order.total}`, ...sharesOf(order.lines).map((s) => `${s.id ? s.name : "Me"}: ₹${s.sum}`)].join("\n");
  return (
    <button type="button" onClick={async () => setCopied((await hand({ text: words })) === "copied")} className="focus-ring mt-3 min-h-11 w-full cursor-pointer rounded-full bg-[#ffc72c] px-4 font-display text-lg font-semibold">
      {copied ? "Copied ✓" : "Share who pays what"}
    </button>
  );
}
