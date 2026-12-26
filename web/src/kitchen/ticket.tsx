"use client";

import { useEffect, useRef } from "react";
import { BigButton } from "@/account/sheet";
import { Amount } from "@/cart/panel";
import { useCart, usePutDish } from "@/cart/use-cart";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, type PlateDish } from "./api";
import { AllergenIcon } from "./icons";
import { useTaste } from "./store";

/** The kitchen ticket. The backend already refused unsafe dishes; this shows what was checked. */
export function Ticket({
  dish,
  onClose,
  onSwap,
}: {
  dish: PlateDish;
  onClose: () => void;
  onSwap?: () => void;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const { diet, avoid } = useTaste();
  const cart = useCart();
  const put = usePutDish();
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
      className="ticket-dialog"
    >
      <div className="pointer-events-none relative z-10 mx-auto -mb-20 size-44 drop-shadow-[4px_8px_0_#0003]">
        <FoodArt food={dish.food} uid="ticket" />
      </div>
      <div className="ticket relative px-6 pt-24">
        <button
          type="button"
          onClick={() => box.current?.close()}
          aria-label="Close"
          className="focus-ring absolute top-3 right-3 grid size-11 cursor-pointer place-items-center rounded-full text-2xl leading-none hover:bg-black/5"
        >
          ×
        </button>
        <h2 className="text-center font-display text-2xl leading-tight font-bold text-balance">{dish.name}</h2>
        <p className="mt-0.5 text-center text-[#66625c]">{dish.restaurant}</p>

        <dl className="mt-5 grid grid-cols-3 border-y-2 border-dashed border-[#d8d2c8] py-3 text-center font-display">
          {[
            [`₹${dish.price}`, "to pay"],
            [`${dish.minutes}`, "minutes"],
            [`${dish.spice}/5`, "spicy"],
          ].map(([big, small]) => (
            <div key={small} className="flex flex-col-reverse">
              <dt className="text-sm text-[#66625c]">{small}</dt>
              <dd className="text-3xl font-bold tabular-nums">{big}</dd>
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

        <div className="mt-5 flex flex-col gap-2">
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
