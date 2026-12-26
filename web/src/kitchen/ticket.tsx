"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useMyTaste } from "@/account/profile-keeper";
import { BigButton } from "@/account/sheet";
import { Amount } from "@/cart/panel";
import { useCart, usePutDish } from "@/cart/use-cart";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, getMenu, type PlateDish } from "./api";
import { AllergenIcon } from "./icons";
import { Star } from "./shop";
import { SizeCards } from "./sizes";
import { useTaste } from "./store";

/** The kitchen ticket. The backend already refused unsafe dishes; this shows what was checked. */
export function Ticket({
  dish: first,
  onClose,
  onMenu,
  onSwap,
}: {
  dish: PlateDish;
  onClose: () => void;
  onMenu: (restaurant: string) => void;
  onSwap?: () => void;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const { diet, avoid } = useTaste();
  const cart = useCart();
  const put = usePutDish();
  const taste = useMyTaste();
  /** Another size, or the same food from another kitchen. */
  const [dish, setDish] = useState(first);
  const { data: menu, isError } = useQuery({
    queryKey: ["menu", taste, dish.id],
    queryFn: () => getMenu(taste, dish.id),
    placeholderData: keepPreviousData,
  });
  const here = menu?.name === dish.restaurant ? menu : undefined;
  const sizes = here?.foods.find((f) => f.food === dish.food)?.choices ?? [];
  const others = here?.elsewhere ?? [];
  // Until the answer is here, keep the room for it. Most dishes have a choice.
  const waiting = !menu && !isError;
  const two = waiting || sizes.length > 1 || others.length > 0;
  const inCart = cart?.lines.find((l) => l.dish_id === dish.id && !l.eater)?.quantity ?? 0;
  useEffect(() => {
    if (!box.current?.open) box.current?.showModal();
  }, []);

  const checks = [
    diet === "nonveg" ? null : `${DIET_LABEL[diet]} only`,
    ...avoid.map((a) => `No ${ALLERGEN_LABEL[a].toLowerCase()} listed`),
    "Open now",
    "No extra fees",
  ].filter(Boolean);

  return (
    <dialog
      ref={box}
      onClose={onClose}
      onClick={(e) => e.target === box.current && box.current.close()}
      aria-label={dish.name}
      className={`ticket-dialog ticket-dish ${two ? "ticket-two" : ""}`}
    >
      <div className="ticket-art pointer-events-none drop-shadow-[4px_8px_0_#0003]">
        <FoodArt food={dish.food} uid="ticket" />
      </div>
      <div className="ticket ticket-long no-scrollbar relative overflow-x-clip overflow-y-auto px-5 min-[380px]:px-6">
        <button
          type="button"
          onClick={() => box.current?.close()}
          aria-label="Close"
          className="focus-ring absolute top-3 right-3 grid size-11 cursor-pointer place-items-center rounded-full text-2xl leading-none hover:bg-black/5"
        >
          ×
        </button>
        <div className="ticket-facts min-w-0">
        <h2 className="text-center font-display text-2xl leading-tight font-bold text-balance">{dish.name}</h2>
        <button
          type="button"
          onClick={() => {
            box.current?.close();
            onMenu(dish.id);
          }}
          aria-label={`${dish.restaurant}, see the menu`}
          className="focus-ring mx-auto flex min-h-11 cursor-pointer items-center gap-2 rounded-full px-3 font-display font-semibold underline decoration-2 underline-offset-4 hover:bg-black/5"
        >
          {dish.restaurant}
          <svg viewBox="0 0 24 24" aria-hidden="true" className="size-4 shrink-0">
            <path d="M8 4l8 8-8 8" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>

        <dl className="mt-2 grid grid-cols-4 border-y-2 border-dashed border-[#d8d2c8] py-3 text-center font-display">
          {[
            [`₹${dish.price}`, "to pay"],
            [`${dish.minutes}`, "minutes"],
            [`${dish.spice}/5`, "spicy"],
            [<Star key="s">{dish.rating.toFixed(1)}</Star>, "rated"],
          ].map(([big, small]) => (
            <div key={String(small)} className="flex flex-col-reverse">
              <dt className="text-sm text-[#66625c]">{small}</dt>
              <dd className="flex justify-center text-2xl font-bold tabular-nums min-[380px]:text-[1.7rem]">{big}</dd>
            </div>
          ))}
        </dl>

        <div className="relative mt-4 min-h-20">
          <ul className="space-y-1 pr-32">
            {checks.map((c) => (
              <li key={c} className="flex gap-2">
                <span className="font-bold text-[#12803c]" aria-hidden="true">✓</span>
                {c}
              </li>
            ))}
          </ul>
          <span aria-hidden="true" className="stamp">
            Checked
          </span>
        </div>

        {dish.allergens.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
            <span className="text-[#66625c]">Contains</span>
            {dish.allergens.map((a) => (
              <span key={a} className="flex items-center gap-1.5 font-semibold">
                <span className="size-6"><AllergenIcon of={a} /></span>
                {ALLERGEN_LABEL[a]}
              </span>
            ))}
          </div>
        )}

        </div>

        <div className="ticket-choices min-w-0">
          {waiting && <div aria-hidden="true" className="mt-3 h-21 animate-pulse rounded-2xl bg-[#f1ece2]" />}
          {sizes.length > 1 && <SizeCards choices={sizes} picked={dish.id} onPick={setDish} />}
        {others.length > 0 && (
          <div className="mt-4">
            <h3 className="font-display font-semibold">Also made by</h3>
            <ul className="no-scrollbar -mx-5 mt-1.5 flex gap-2 overflow-x-auto px-5 py-1 min-[380px]:-mx-6 min-[380px]:px-6 min-[640px]:mx-0 min-[640px]:flex-wrap min-[640px]:px-0">
              {others.map((d) => (
                <li key={d.id}>
                  <button
                    type="button"
                    onClick={() => setDish(d)}
                    className="focus-ring min-h-14 cursor-pointer rounded-2xl bg-[#f1ece2] px-3.5 py-2 text-left font-display leading-tight whitespace-nowrap transition-transform active:scale-[.96]"
                  >
                    <span className="block font-semibold">{d.restaurant}</span>
                    <span className="flex items-center gap-2 text-[#5d574e] tabular-nums">
                      ₹{d.price} · {d.minutes} min · <Star>{d.rating.toFixed(1)}</Star>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        </div>

        <div className="ticket-end mt-3 flex flex-col gap-2">
          {inCart > 0 ? (
            <div className="flex min-h-13 items-center justify-between gap-3">
              <span className="font-display text-lg font-semibold">In your dabba</span>
              <Amount name={dish.name} quantity={inCart} onChange={(n) => void put(dish, n)} />
            </div>
          ) : (
            <BigButton
              onClick={() => {
                box.current?.close();
                void put(dish, 1);
              }}
            >
              Into my dabba
            </BigButton>
          )}
          {onSwap && (
            <button
              type="button"
              onClick={() => {
                onSwap();
                box.current?.close();
              }}
              className="focus-ring min-h-12 w-full cursor-pointer rounded-full border-2 border-coal font-display text-lg font-semibold transition-transform active:scale-[.97]"
            >
              Swap this dish
            </button>
          )}
        </div>
      </div>
    </dialog>
  );
}
