"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Part } from "@/account/part";
import { auth } from "@/auth/client";
import { FoodArt } from "@/food/food-art";
import { getOrders, type Order } from "./api";

const FEW = 3;
const STATUS: Record<Order["status"], string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Cooking",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export function Orders() {
  const id = auth.useSession().data?.user.id;
  const { data } = useQuery({ queryKey: ["orders", id], enabled: !!id, queryFn: getOrders, staleTime: 5000 });
  const [all, setAll] = useState(false);
  if (!data?.length) return null;
  return (
    <Part title="My orders">
      <ul className="space-y-3">
        {(all ? data : data.slice(0, FEW)).map((o) => (
          <li key={o.id} className="flex items-center gap-4 rounded-3xl bg-white/8 p-3 pr-5">
            <span aria-hidden="true" className="flex shrink-0 [&>*+*]:-ml-8">
              {o.lines.slice(0, 3).map((l) => (
                <span key={l.dish_id} className="block size-14">
                  <FoodArt food={l.food} uid={`${o.id}-${l.dish_id}`} />
                </span>
              ))}
            </span>
            <div className="min-w-0 flex-1 font-display leading-tight">
              <p className="line-clamp-2 text-lg leading-tight font-bold">{o.lines.map((l) => (l.quantity > 1 ? `${l.quantity} ${l.name}` : l.name)).join(", ")}</p>
              <p className="mt-0.5 text-white/65">
                {o.restaurant.name} · {new Date(o.placed_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}
                {o.placed_by !== "website" && ` · by ${o.placed_by}`}
              </p>
            </div>
            <div className="shrink-0 text-right font-display leading-tight">
              <p className="text-xl font-bold tabular-nums">₹{o.total}</p>
              <p className="font-semibold text-[#ffc72c]">{STATUS[o.status]}</p>
            </div>
          </li>
        ))}
      </ul>
      {data.length > FEW && !all && (
        <button type="button" onClick={() => setAll(true)} className="focus-ring mt-2 min-h-11 cursor-pointer rounded font-display font-semibold underline underline-offset-4">
          Show all
        </button>
      )}
    </Part>
  );
}
