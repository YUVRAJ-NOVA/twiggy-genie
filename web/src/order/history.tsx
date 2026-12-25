"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Part } from "@/account/part";
import { auth } from "@/auth/client";
import { FoodArt } from "@/food/food-art";
import { getOrders } from "./api";
import { useLive } from "./live";
import { STATUS } from "./words";

const FEW = 3;

function useOrders() {
  const id = auth.useSession().data?.user.id;
  return useQuery({ queryKey: ["orders", id], enabled: !!id, queryFn: getOrders, staleTime: 5000 });
}

export function Orders() {
  const { data } = useOrders();
  if (!data?.length) return null;
  return (
    <Part title="My orders">
      <OrderList />
    </Part>
  );
}

/** `onAgain` puts the dishes of an old order into the cart. */
export function OrderList({ onAgain }: { onAgain?: (id: string) => void }) {
  const { data = [] } = useOrders();
  const track = useLive((s) => s.track);
  const [all, setAll] = useState(false);
  return (
    <>
      <ul className="space-y-3">
        {(all ? data : data.slice(0, FEW)).map((o) => (
          <li key={o.id}>
            <button type="button" onClick={() => track(o.id)} className="focus-ring flex w-full cursor-pointer items-center gap-4 rounded-3xl bg-white/8 p-3 pr-5 text-left transition-colors hover:bg-white/14">
            <span aria-hidden="true" className="flex shrink-0 [&>*+*]:-ml-8">
              {o.lines.slice(0, 3).map((l) => (
                <span key={l.dish_id} className="block size-14">
                  <FoodArt food={l.food} uid={`${o.id}-${l.dish_id}`} />
                </span>
              ))}
            </span>
            <span className="block min-w-0 flex-1 font-display leading-tight">
              <span className="line-clamp-2 text-lg leading-tight font-bold">{o.lines.map((l) => (l.quantity > 1 ? `${l.quantity} ${l.name}` : l.name)).join(", ")}</span>
              <span className="mt-0.5 block text-white/65">
                {o.restaurant.name} · {new Date(o.placed_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}
                {o.placed_by !== "website" && ` · by ${o.placed_by}`}
              </span>
            </span>
            <span className="block shrink-0 text-right font-display leading-tight">
              <span className={`block text-xl font-bold tabular-nums ${o.status === "CANCELLED" ? "line-through opacity-60" : ""}`}>₹{o.total}</span>
              <span className={`block font-semibold ${o.status === "CANCELLED" ? "text-[#7fd6a0]" : "text-[#ffc72c]"}`}>
                {o.status === "CANCELLED" ? `₹${o.refunded} back` : STATUS[o.status]}
              </span>
            </span>
            </button>
            {onAgain && (
              <button type="button" onClick={() => onAgain(o.id)} className="focus-ring mt-1 ml-3 min-h-11 cursor-pointer rounded-xl px-2 font-display font-semibold text-[#ffc72c] underline underline-offset-4">
                Order this again
              </button>
            )}
          </li>
        ))}
      </ul>
      {data.length > FEW && !all && (
        <button type="button" onClick={() => setAll(true)} className="focus-ring mt-2 min-h-11 cursor-pointer rounded font-display font-semibold underline underline-offset-4">
          Show all
        </button>
      )}
    </>
  );
}
