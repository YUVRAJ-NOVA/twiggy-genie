"use client";

import { keepPreviousData, QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getCities, getFoods, getPlate, type PlateDish } from "./api";
import { Counter } from "./counter";
import { Dock } from "./dock";
import { HEAT } from "./heat";
import { HeatSlider } from "./heat-slider";
import { useTaste } from "./store";
import { Thali } from "./thali";
import { Ticket } from "./ticket";

const BOWLS = 6;
const waiting: (PlateDish | null | undefined)[] = Array(BOWLS).fill(undefined);

/** Fixed places for the chillies that drop in as the heat goes up. */
const CHILLIES = [
  [6, 18, 20], [88, 12, -30], [46, 6, 70], [93, 58, 15], [3, 66, -50],
  [70, 4, 40], [30, 84, 10], [22, 5, -15], [80, 88, 60], [55, 90, -40],
  [97, 34, 80], [13, 42, 100], [38, 30, -70], [62, 74, 30], [10, 90, 0],
];

const subscribe = (done: () => void) => useTaste.persist.onFinishHydration(done);

function useRemembered() {
  // Saved choices exist only in the browser, so read them after the first paint.
  useEffect(() => void useTaste.persist.rehydrate(), []);
  return useSyncExternalStore(
    subscribe,
    () => useTaste.persist.hasHydrated(),
    () => false,
  );
}

function Page() {
  const ready = useRemembered();
  const { city, diet, avoid, spice, setCity, setSpice } = useTaste();
  const taste = { city, diet, avoid };
  const [seed, setSeed] = useState(1);
  const [open, setOpen] = useState<{ dish: PlateDish; onPlate: boolean } | null>(null);
  const onPlate = useRef<(PlateDish | null | undefined)[]>(waiting);
  const change = useRef<{ all?: boolean; swap?: PlateDish }>({});

  const plate = useQuery({
    queryKey: ["plate", taste, spice, seed],
    enabled: ready,
    gcTime: 0,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { all, swap } = change.current;
      const now = all ? [] : onPlate.current.filter((d) => d && d.id !== swap?.id);
      const answer = await getPlate(taste, {
        spice,
        seed,
        count: BOWLS,
        keep: now.map((d) => d!.id),
        skip: swap ? [swap.food] : [],
      });
      change.current = {};
      // Dishes that stay keep their own bowl; new ones fill the gaps.
      const fresh = answer.dishes.filter((d) => !now.some((n) => n!.id === d.id));
      const slots = waiting.map((_, i) => {
        const old = onPlate.current[i];
        const stays = old && !all && answer.dishes.find((d) => d.id === old.id);
        return stays || fresh.shift() || null;
      });
      onPlate.current = slots;
      return { slots, exact: answer.exact_spice };
    },
  });

  const foods = useQuery({
    queryKey: ["foods", taste],
    enabled: ready,
    placeholderData: keepPreviousData,
    queryFn: () => getFoods(taste),
  });

  const cities = useQuery({ queryKey: ["cities"], queryFn: getCities, staleTime: Infinity });

  async function pickFood(food: string) {
    const { dishes } = await getPlate(taste, { food, count: 1, seed });
    if (dishes[0]) setOpen({ dish: dishes[0], onPlate: false });
  }

  const heat = HEAT[spice];
  const slots = plate.data?.slots ?? waiting;
  const shown = slots.filter(Boolean).length;

  return (
    <div data-heat={spice} className="kitchen">
      <main className="relative isolate overflow-hidden">
        <div aria-hidden="true" className="absolute inset-0 -z-10">
          {CHILLIES.map(([x, y, a], i) => (
            <motion.svg
              key={i}
              viewBox="-10 -6 22 12"
              className="absolute w-[clamp(60px,9vw,130px)]"
              style={{ left: `${x}%`, top: `${y}%`, x: "-50%", rotate: a }}
              initial={false}
              animate={i < spice * 3 ? { y: 0, scale: 1, opacity: 1 } : { y: -260, scale: 0.4, opacity: 0 }}
              transition={{ type: "spring", stiffness: 130, damping: 13, delay: (i % 5) * 0.05 }}
            >
              <path d="M-7 0C-3-5 5-4 10 1C4 1-2 5-7 0Z" fill="var(--heat-deep)" />
              <path d="M-7 0C-9-1-9-3-10-4" stroke="var(--heat-deep)" strokeWidth="1.4" fill="none" strokeLinecap="round" />
            </motion.svg>
          ))}
        </div>

        <header className="relative z-10 flex items-center justify-between px-4 pt-3 sm:px-8 sm:pt-5">
          <p className="font-modak text-4xl leading-none sm:text-5xl">Genie</p>
          <label className="relative">
            <span className="sr-only">City</span>
            <select
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="focus-ring min-h-11 cursor-pointer rounded-full bg-white px-4 font-display font-semibold text-coal"
            >
              {(cities.data ?? [city]).map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
        </header>

        <div className="stage">
          <div className="word" aria-hidden="true">
            <AnimatePresence mode="popLayout" initial={false}>
              <motion.span
                key={heat.word}
                lang="hi"
                className="block origin-bottom font-modak whitespace-nowrap"
                style={{ fontSize: `${heat.size}em` }}
                initial={{ y: "60%", scaleY: 0.3, opacity: 0 }}
                animate={{ y: 0, scaleY: 1, opacity: 1 }}
                exit={{ y: "-40%", scaleY: 0.5, opacity: 0 }}
                transition={{ type: "spring", stiffness: 300, damping: 17 }}
              >
                {heat.word}
              </motion.span>
            </AnimatePresence>
          </div>

          <div className="ask">
            <h1 className="font-display text-2xl leading-tight font-bold sm:text-4xl">Aaj kitna teekha?</h1>
            <div className="mt-3">
              <HeatSlider value={spice} onChange={setSpice} />
            </div>
            <p role="status" className="mt-3 min-h-6 font-display font-semibold">
              {plate.isError ? (
                <button type="button" onClick={() => plate.refetch()} className="focus-ring cursor-pointer rounded underline underline-offset-4">
                  Kitchen is offline. Try again
                </button>
              ) : plate.data && shown === 0 ? (
                "Nothing here is safe for you. Try another city."
              ) : plate.data && !plate.data.exact ? (
                "Closest we can safely get"
              ) : (
                ""
              )}
            </p>
          </div>

          <div className="plate">
            <Thali
              slots={slots}
              onPick={(dish) => setOpen({ dish, onPlate: true })}
              onSurprise={() => {
                change.current = { all: true };
                setSeed((s) => s + 1);
              }}
            />
          </div>
        </div>
      </main>

      {foods.data && (
        <Counter foods={foods.data} onPick={pickFood} onOpen={(dish) => setOpen({ dish, onPlate: false })} />
      )}
      <Dock />

      {open && (
        <Ticket
          key={open.dish.id}
          dish={open.dish}
          onClose={() => setOpen(null)}
          onSwap={
            open.onPlate
              ? () => {
                  change.current = { swap: open.dish };
                  setSeed((s) => s + 1);
                }
              : undefined
          }
        />
      )}
    </div>
  );
}

export function Kitchen() {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user">
        <Page />
      </MotionConfig>
    </QueryClientProvider>
  );
}
