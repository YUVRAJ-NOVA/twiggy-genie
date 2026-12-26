"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import type { CSSProperties } from "react";
import { useMyTaste } from "@/account/profile-keeper";
import { FoodArt } from "@/food/food-art";
import { getRestaurants } from "./api";
import { cloth, Facts } from "./shop";

/** A street of small shops. A closed one has its shutter down. */
export function Restaurants({ onOpen }: { onOpen: (id: string) => void }) {
  const taste = useMyTaste();
  const { data, isError, refetch } = useQuery({
    queryKey: ["restaurants", taste],
    queryFn: () => getRestaurants(taste),
    placeholderData: keepPreviousData,
  });
  if (isError)
    return (
      <button type="button" onClick={() => refetch()} className="focus-ring mt-8 min-h-11 cursor-pointer rounded font-display text-lg font-semibold underline underline-offset-4">
        Kitchen is offline. Try again
      </button>
    );
  return (
    <ul className="mt-8 grid min-h-svh content-start gap-x-5 gap-y-7 min-[480px]:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      {!data &&
        [0, 1, 2, 3].map((i) => (
          <li key={i} aria-hidden="true" className="h-64 animate-pulse rounded-2xl bg-white/8" style={{ animationDelay: `${i * 90}ms` }} />
        ))}
      {data?.map((r, i) => (
        <motion.li
          key={r.id}
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: "spring", stiffness: 380, damping: 28, delay: Math.min(i, 8) * 0.03 }}
        >
          <button
            type="button"
            onClick={() => onOpen(r.id)}
            style={{ "--cloth": r.is_open ? cloth(r.cuisine) : "#8f9a9e" } as CSSProperties}
            className="focus-ring group block w-full cursor-pointer rounded-2xl text-left transition-transform active:scale-[.98]"
          >
            <span className="awning relative z-10 -mx-1 block rounded-t-xl" />
            <span className={`-mt-3 flex h-32 items-center justify-center gap-1 overflow-hidden px-3 pt-4 ${r.is_open ? "bg-[#fff0c9]" : "shutter"}`}>
              {r.is_open ? (
                r.pictures.map((food, n) => (
                  <span
                    key={food}
                    className="aspect-square w-[30%] max-w-28 transition-transform duration-300 ease-[cubic-bezier(.3,1.8,.5,1)] group-hover:-translate-y-1.5"
                    style={{ transitionDelay: `${n * 45}ms` }}
                  >
                    <FoodArt food={food} uid={`${r.id}-${n}`} />
                  </span>
                ))
              ) : (
                <span className="rounded-lg bg-coal px-3 py-1 font-display text-lg font-semibold">Closed now</span>
              )}
            </span>
            <span className="block rounded-b-2xl bg-[#fffdf8] px-4 pt-3 pb-3.5 text-coal">
              <span className="flex items-baseline justify-between gap-2 font-display leading-tight">
                <span className="text-xl font-bold">{r.name}</span>
                <span className="shrink-0 font-semibold text-[#5d574e]">{r.cuisine}</span>
              </span>
              <span className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 font-display font-semibold">
                <Facts of={r} />
              </span>
              <span className={`mt-1.5 block font-display font-semibold ${r.dishes ? "text-[#0f6b32]" : "text-[#a3190f]"}`}>
                {r.dishes ? `${r.dishes} ${r.dishes === 1 ? "dish" : "dishes"} for you` : "Nothing safe for you"}
              </span>
            </span>
          </button>
        </motion.li>
      ))}
    </ul>
  );
}
