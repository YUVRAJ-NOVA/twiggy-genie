"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, type FoodCard, type PlateDish } from "./api";
import { Lid } from "./icons";
import { Restaurants } from "./restaurants";
import { Results, SearchBox } from "./search";
import { useTaste } from "./store";

/** Every food Twiggy sells. The ones this person must not have sit under a lid. */
export function Counter({
  foods,
  onPick,
  onOpen,
  onMenu,
}: {
  foods: FoodCard[];
  onPick: (food: string) => void;
  onOpen: (dish: PlateDish) => void;
  onMenu: (restaurant: string) => void;
}) {
  const { diet, city } = useTaste();
  const [text, setText] = useState("");
  const [by, setBy] = useState<"food" | "restaurant">("food");
  const [asked, setAsked] = useState<string | null>(null);
  const safe = foods.filter((f) => !f.blocked).length;

  const why = (f: FoodCard) => {
    if (f.blocked === "allergen") return `Has ${f.blocked_by.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(" and ")}`;
    if (f.blocked === "diet") return { veg: "Not veg", jain: "Not Jain", eggetarian: "Has meat", nonveg: "" }[diet];
    return `Not in ${city}`;
  };

  return (
    <section className="relative overflow-clip bg-coal px-4 pt-14 pb-44 text-white sm:px-8">
      <div className="mx-auto max-w-6xl">
        <h2 className="flex flex-wrap items-end gap-x-4 font-display">
          <span className="relative inline-block overflow-hidden font-modak text-[clamp(6rem,17vw,13rem)] leading-[.86] text-[#ffc72c] tabular-nums">
            <AnimatePresence mode="popLayout" initial={false}>
              <motion.span
                key={safe}
                className="inline-block"
                initial={{ y: "80%", opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                exit={{ y: "-80%", opacity: 0 }}
                transition={{ type: "spring", stiffness: 240, damping: 22 }}
              >
                {safe}
              </motion.span>
            </AnimatePresence>
          </span>
          <span className="pb-3 text-2xl leading-tight font-semibold sm:pb-7 sm:text-4xl">
            foods you can have <br />
            <span className="text-white/60">Tap a lid to see why not</span>
          </span>
        </h2>

        <SearchBox text={text} onChange={setText} />
        {text.trim() ? (
          <Results key={city} text={text} onChange={setText} onOpen={onOpen} />
        ) : (
        <>
        <div role="group" aria-label="Browse by" className="mt-8 flex w-fit rounded-full bg-white/10 p-1 font-display text-lg font-semibold">
          {(["food", "restaurant"] as const).map((k) => (
            <button
              key={k}
              type="button"
              aria-pressed={by === k}
              onClick={() => setBy(k)}
              className={`focus-ring relative min-h-11 cursor-pointer rounded-full px-5 transition-colors ${by === k ? "text-coal" : "text-white"}`}
            >
              {by === k && (
                <motion.span layoutId="browse-by" className="absolute inset-0 rounded-full bg-[#ffc72c]" transition={{ type: "spring", stiffness: 480, damping: 34 }} />
              )}
              <span className="relative">{k === "food" ? "Foods" : "Restaurants"}</span>
            </button>
          ))}
        </div>
        {by === "restaurant" ? (
          <Restaurants onOpen={onMenu} />
        ) : (
        <ul className="mt-8 grid grid-cols-3 gap-x-4 gap-y-7 sm:grid-cols-5 sm:gap-x-7 lg:grid-cols-7">
          {foods.map((f, i) => (
            <li key={f.food}>
              <motion.button
                type="button"
                onClick={() => (f.blocked ? setAsked(asked === f.food ? null : f.food) : onPick(f.food))}
                aria-label={f.blocked ? `${f.name}. Blocked: ${why(f)}` : `${f.name}, from ${f.from_price} rupees`}
                className="focus-ring group block w-full cursor-pointer rounded-2xl text-center"
                whileTap={f.blocked ? { x: [0, -5, 5, -3, 0] } : { scale: 0.94 }}
              >
                <span className="relative block aspect-square">
                  <span className={`block size-full transition duration-300 ease-[cubic-bezier(.3,1.8,.5,1)] group-hover:scale-110 group-hover:rotate-6 ${f.blocked ? "opacity-0 delay-200" : ""}`}>
                    <FoodArt food={f.food} uid="c" />
                  </span>
                  <motion.span
                    className="absolute -inset-[3%] block"
                    initial={false}
                    animate={f.blocked ? { scale: 1, opacity: 1, rotate: 0 } : { scale: 1.5, opacity: 0, rotate: 50 }}
                    transition={
                      f.blocked
                        ? { type: "spring", stiffness: 600, damping: 24, delay: (i % 7) * 0.04 }
                        : { duration: 0.35, delay: (i % 7) * 0.04 }
                    }
                  >
                    <Lid />
                  </motion.span>
                  <AnimatePresence>
                    {f.blocked && asked === f.food && (
                      <motion.span
                        initial={{ scale: 0.4, y: 14 }}
                        animate={{ scale: 1, y: 0 }}
                        exit={{ scale: 0.4, opacity: 0 }}
                        transition={{ type: "spring", stiffness: 500, damping: 22 }}
                        className="absolute inset-x-0 top-1/2 z-10 mx-auto w-max max-w-[120%] -translate-y-1/2 rounded-lg bg-[#d9261c] px-2.5 py-1 font-display font-semibold"
                      >
                        {why(f)}
                      </motion.span>
                    )}
                  </AnimatePresence>
                </span>
                <span className={`mt-2.5 block font-display leading-tight font-medium ${f.blocked ? "text-white/60" : ""}`}>
                  {f.name}
                </span>
              </motion.button>
            </li>
          ))}
        </ul>
        )}
        </>
        )}
      </div>
    </section>
  );
}
