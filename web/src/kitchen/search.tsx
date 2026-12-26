"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useChoices } from "@/account/choices";
import { useMyTaste } from "@/account/profile-keeper";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, search, type Allergen, type Found, type PlateDish } from "./api";
import { SIZE_LABEL } from "./sizes";
import { useTaste } from "./store";

const TRY = ["panner", "something sweet", "spicy, no peanuts", "cheap under 100"];

/** Ask the kitchen this soon after a key press. */
const ASK_AFTER = 120;
/** Say "not found" only when the person has stopped typing for this long. */
const BAD_NEWS_AFTER = 700;

export function SearchBox({ text, onChange }: { text: string; onChange: (text: string) => void }) {
  const top = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  function change(next: string) {
    // Bring the box to the top, so results are not hidden behind the dock.
    if (!text && next) top.current?.scrollIntoView({ block: "start", behavior: "smooth" });
    onChange(next);
  }

  return (
    <>
      <div ref={top} className="mt-8 scroll-mt-3" />
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          input.current?.blur(); // Closes the phone keyboard.
        }}
        className="sticky top-3 z-20 max-w-3xl"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true" className="absolute top-1/2 left-5 size-7 -translate-y-1/2 text-coal">
          <path d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM15.5 15.5 21 21" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
        </svg>
        <input
          ref={input}
          type="text"
          value={text}
          maxLength={200}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && onChange("")}
          aria-label="Search dishes"
          placeholder="What are you craving?"
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="search"
          className="focus-ring h-16 w-full rounded-full bg-white pr-16 pl-15 font-display text-lg font-semibold text-coal shadow-[0_10px_30px_#000a] placeholder:text-coal/55 min-[360px]:text-xl sm:h-18 sm:text-2xl"
        />
        {text && (
          <button
            type="button"
            onClick={() => {
              onChange("");
              input.current?.focus();
            }}
            aria-label="Clear search"
            className="focus-ring absolute top-1/2 right-3 grid size-11 -translate-y-1/2 cursor-pointer place-items-center rounded-full text-3xl leading-none text-coal hover:bg-black/5"
          >
            ×
          </button>
        )}
      </form>
      {!text && (
        <ul className="mt-3 flex flex-wrap gap-2">
          {TRY.map((t) => (
            <li key={t}>
              <Pick onClick={() => change(t)}>{t}</Pick>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function Pick({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="focus-ring flex min-h-11 cursor-pointer items-center gap-2 rounded-full border-2 border-white/30 px-4 font-display font-medium whitespace-nowrap transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c]"
    >
      {children}
    </button>
  );
}

function useSettled(value: string, wait: number) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), wait);
    return () => clearTimeout(timer);
  }, [value, wait]);
  return settled;
}

/** Waits, but gives up at once when the next key is pressed. */
const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(signal.reason);
    });
  });

const list = (words: string[]) => words.join(" and ");
const isWord = (word: string) => !/^\d+$/.test(word);
/** "t" may still become tikka or thali, so it is too early to judge it. "eg" can only be egg. */
const tooEarly = (text: string, { understood: u }: Found) =>
  /(^|\s)[^\s\d]{1,2}$/.test(text) && (u.read_as.at(-1) ?? "").length <= 2;

/** One short line: what was found or, if nothing was, the real reason. */
function headline(r: Found, city: string, diet: string, asked: string) {
  const { understood: u } = r;
  if (r.matches) return r.matches === 1 ? "1 dish" : `${r.matches} dishes`;
  if (tooEarly(asked, r)) return "Keep typing…";
  if (r.similar_restaurants.length) return "No such restaurant here. Did you mean:";
  if (r.closed_now[0]) return `${r.closed_now[0].name} is closed now`;

  const unknown = u.unknown_words.filter(isWord);
  const what = u.read_as.filter((w) => isWord(w) && !unknown.includes(w)).join(" ");
  const has = Object.keys(r.hidden_for_safety.allergens) as Allergen[];
  if (has.length) return `Not safe for you. Has ${list(has.map((a) => ALLERGEN_LABEL[a].toLowerCase()))}`;
  if (r.hidden_for_safety.diet) return what ? `“${what}” is not ${diet.toLowerCase()} here` : `Not ${diet.toLowerCase()}`;

  const best = (limit: string) => r.change_one_limit.find((c) => c.limit === limit)?.value;
  const price = best("max_price");
  if (u.max_price && price) return `Nothing under ₹${u.max_price}. Cheapest is ₹${price}`;
  const minutes = best("max_minutes");
  if (u.max_minutes && minutes) return `Nothing in ${u.max_minutes} min. Fastest is ${minutes} min`;

  if (!what && unknown.length) return `No “${unknown.join(" ")}” on Twiggy yet`;
  const kind = [u.spicy && "spicy", u.diet && DIET_LABEL[u.diet], what || "match"].filter(Boolean).join(" ");
  return `No ${kind} in ${city} right now`;
}

const dishWords = (u: Found["understood"]) =>
  u.read_as.filter((w) => isWord(w) && w.length > 2 && !u.unknown_words.includes(w)).join(" ");

const SORTED = { best: null, cheapest: "Cheapest first", fastest: "Fastest first", spiciest: "Spiciest first", top_rated: "Best rated first" };

/** What Genie understood, so a wrong guess is easy to notice. */
function heard({ understood: u }: Found) {
  const what = dishWords(u);
  return [
    what && what[0].toUpperCase() + what.slice(1),
    u.size && SIZE_LABEL[u.size],
    u.diet && DIET_LABEL[u.diet],
    u.spicy === null ? null : u.spicy ? "Spicy" : "Not spicy",
    ...u.avoid.map((a) => `No ${ALLERGEN_LABEL[a].toLowerCase()}`),
    u.max_price && `Under ₹${u.max_price}`,
    u.max_minutes && `In ${u.max_minutes} min`,
    u.light && "Light",
    u.sort && SORTED[u.sort],
  ].filter(Boolean);
}

export function Results({
  text,
  onChange,
  onOpen,
}: {
  text: string;
  onChange: (text: string) => void;
  onOpen: (dish: PlateDish) => void;
}) {
  const { city, diet } = useTaste();
  const { offerCity } = useChoices();
  const taste = useMyTaste();
  // A space at the end matters: it says the last word is finished.
  const typed = text.trimStart();
  const asked = useSettled(typed, ASK_AFTER);
  const stopped = useSettled(typed, BAD_NEWS_AFTER) === typed;
  const [allOf, setAllOf] = useState<string | null>(null);
  const all = allOf === asked;

  const { data, isError, refetch } = useQuery({
    queryKey: ["search", taste, asked, all],
    placeholderData: keepPreviousData,
    queryFn: async ({ signal }) => {
      const found = await search(taste, asked, all, signal);
      const { unknown_words, max_price, max_minutes } = found.understood;
      const unsure = tooEarly(asked, found) || unknown_words.length > 0 || max_price !== null || max_minutes !== null;
      // The next letter may fix it, so keep the earlier results on screen for a moment.
      if (!found.matches && unsure) await pause(BAD_NEWS_AFTER, signal);
      return found;
    },
  });

  if (isError)
    return (
      <div role="alert" className="mt-8">
        <Pick onClick={() => refetch()}>Kitchen is offline. Try again</Pick>
      </div>
    );
  if (!data)
    return (
      <div aria-hidden="true" className="mt-8 grid min-h-svh grid-cols-2 content-start gap-7 sm:grid-cols-3 lg:grid-cols-5">
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="aspect-square animate-pulse rounded-full bg-white/8" style={{ animationDelay: `${i * 90}ms` }} />
        ))}
      </div>
    );

  const { understood: u } = data;
  const dishes = (data.matches ? data.restaurants : data.alternatives).flatMap((r) =>
    r.dishes.map((d) => ({ ...d, restaurant: r.name })),
  );
  const only = u.foods.length === 1 ? u.foods[0] : undefined;
  const notFound = u.unknown_words.filter(isWord);
  const understood = heard(data).slice(data.matches || !u.read_as.some((w) => w.length > 2 && !u.unknown_words.includes(w)) ? 0 : 1);

  return (
    <div className="mt-6 min-h-svh">
      {data.suggestions.length > 0 && (
        <ul aria-label="Suggestions" className="no-scrollbar -mx-4 mb-6 flex gap-2 overflow-x-auto px-4 py-1 sm:mx-0 sm:flex-wrap sm:px-0">
          {data.suggestions.map((s) => (
            <li key={s.text}>
              <Pick onClick={() => onChange(s.text)}>
                {s.food && (
                  <span className="-ml-3 size-8 shrink-0">
                    <FoodArt food={s.food} uid={`g-${s.food}`} />
                  </span>
                )}
                {s.text}
              </Pick>
            </li>
          ))}
        </ul>
      )}

      <div role="status" className="font-display">
        <p className="text-2xl leading-tight font-bold text-balance sm:text-4xl">{headline(data, city, DIET_LABEL[diet], asked)}</p>
        {understood.length > 0 && <p className="mt-1 text-lg font-medium text-[#ffc72c]">{understood.join(" · ")}</p>}
        {stopped && data.matches > 0 && notFound.length > 0 && (
          <p className="mt-1 text-lg font-medium text-white/70">No “{notFound.join(" ")}” here, so this is the rest</p>
        )}
        {data.matches > 0 && notFound.length === 0 && !u.all_words_matched && (
          <p className="mt-1 text-lg font-medium text-white/70">No dish has all of that. These come close</p>
        )}
        {stopped && u.cannot_check.length > 0 && (
          <p className="mt-2 w-fit rounded-lg bg-[#d9261c] px-3 py-1 font-semibold">
            Menus don’t say if there is {list(u.cannot_check)}. Ask the restaurant.
          </p>
        )}
      </div>

      {data.similar_restaurants.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-2">
          {data.similar_restaurants
            .filter((r) => r.city === city)
            .map((r) => (
              <li key={r.id}>
                <Pick onClick={() => onChange(r.name)}>{r.name}</Pick>
              </li>
            ))}
        </ul>
      )}
      {data.other_cities.length > 0 && (
        <ul aria-label="Cities that have it" className="mt-4 flex flex-wrap items-center gap-2">
          <li aria-hidden="true" className="mr-1 font-display text-lg font-semibold">But it is in</li>
          {data.other_cities.map((c) => (
            <li key={c.city}>
              <Pick onClick={() => offerCity(c.city, { km: c.km, food: only, what: only?.replaceAll("-", " ") ?? dishWords(u) })}>
                {c.city} <b className="text-[#ffc72c] tabular-nums">{c.matches}</b>
              </Pick>
            </li>
          ))}
        </ul>
      )}
      {!data.matches && dishes.length > 0 && (
        <p className="mt-8 font-display text-xl font-semibold text-white/70">Safe for you in {city}</p>
      )}

      <ul className="mt-6 grid grid-cols-2 gap-x-4 gap-y-8 sm:grid-cols-3 sm:gap-x-7 lg:grid-cols-5">
        {dishes.map((d, i) => (
          <motion.li
            key={d.id}
            initial={{ opacity: 0, scale: 0.8, y: 16 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            transition={{ type: "spring", stiffness: 420, damping: 28, delay: Math.min(i, 8) * 0.02 }}
            className="[contain-intrinsic-size:auto_260px] [content-visibility:auto]"
          >
            <button
              type="button"
              onClick={() => onOpen(d)}
              className="focus-ring group block w-full cursor-pointer rounded-2xl text-left transition-transform active:scale-[.96]"
            >
              <span className="relative block aspect-square transition duration-300 ease-[cubic-bezier(.3,1.8,.5,1)] group-hover:rotate-6">
                <FoodArt food={d.food} uid={`s${i}`} />
              </span>
              <span className="mt-2 flex items-baseline justify-between gap-2 font-display">
                <span className="text-2xl font-bold text-[#ffc72c] tabular-nums">₹{d.price}</span>
                <span className="font-medium tabular-nums">{d.minutes} min</span>
              </span>
              <span className="block font-display text-lg leading-tight font-semibold">{d.name}</span>
              <span className="block text-white/65">{d.restaurant}</span>
            </button>
          </motion.li>
        ))}
      </ul>
      {!all && data.matches > dishes.length && (
        <div className="mt-10 flex justify-center">
          <Pick onClick={() => setAllOf(asked)}>Show all</Pick>
        </div>
      )}
    </div>
  );
}
