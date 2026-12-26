"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, type CSSProperties } from "react";
import { useMyTaste } from "@/account/profile-keeper";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, getMenu, type PlateDish } from "./api";
import { Lid } from "./icons";
import { cloth, Facts } from "./shop";
import { SizeCards } from "./sizes";

/** Everything one kitchen makes, in every size. What this person must not have is under a lid. */
export function MenuDrawer({
  id,
  onClose,
  onPick,
}: {
  id: string;
  onClose: () => void;
  onPick: (dish: PlateDish) => void;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const taste = useMyTaste();
  const { data: menu, isError, refetch } = useQuery({ queryKey: ["menu", taste, id], queryFn: () => getMenu(taste, id) });
  useEffect(() => {
    if (!box.current?.open) box.current?.showModal();
  }, []);
  const mine = menu?.foods.filter((f) => !f.blocked) ?? [];
  const lids = menu?.foods.filter((f) => f.blocked) ?? [];

  return (
    <dialog
      ref={box}
      aria-label={menu ? `Menu of ${menu.name}` : "Menu"}
      onClose={onClose}
      onPointerDown={(e) => e.target === box.current && box.current.close()}
      className="drawer menu-drawer"
    >
      <div className="flex h-full flex-col bg-[#fff6df]" style={{ "--cloth": menu ? cloth(menu.cuisine) : "#d8d2c8" } as CSSProperties}>
        <div className="awning shrink-0" />
        <header className="flex items-start justify-between gap-3 px-5 pt-3 pb-4">
          <div className="min-w-0">
            <h2 className="font-modak text-4xl leading-[.95] text-balance">{menu?.name ?? (isError ? "Oh no" : "…")}</h2>
            {menu && (
              <p className="mt-1.5 flex flex-wrap gap-x-3.5 gap-y-0.5 font-display text-lg leading-tight font-semibold">
                <span>{menu.cuisine}</span>
                <Facts of={menu} />
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={() => box.current?.close()}
            aria-label="Close"
            className="focus-ring grid size-11 shrink-0 cursor-pointer place-items-center rounded-full bg-coal text-2xl leading-none text-white"
          >
            ×
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-x-clip overflow-y-auto overscroll-contain px-5 pb-8">
          {isError && (
            <button type="button" onClick={() => refetch()} className="focus-ring min-h-11 cursor-pointer rounded font-display text-lg font-semibold underline underline-offset-4">
              Kitchen is offline. Try again
            </button>
          )}
          {menu && !menu.is_open && (
            <p className="mb-4 rounded-xl bg-coal px-4 py-2.5 font-display text-lg font-semibold text-white">Closed now. You can look, not order.</p>
          )}
          {menu && mine.length === 0 && (
            <p className="font-display text-xl font-semibold">Nothing here is safe for you.</p>
          )}
          <ul className="space-y-5">
            {mine.map((f) => (
              <li key={f.food} inert={!menu?.is_open} className="flex gap-3 min-[420px]:gap-4">
                <span className={`block size-16 shrink-0 drop-shadow-[2px_4px_0_#0002] min-[420px]:size-22 ${menu?.is_open ? "" : "grayscale"}`}>
                  <FoodArt food={f.food} uid={`m-${f.food}`} />
                </span>
                <div className="min-w-0 flex-1">
                  <h3 className="font-display text-xl leading-tight font-bold">{f.name}</h3>
                  <SizeCards
                    choices={f.choices}
                    onPick={(dish) => {
                      box.current?.close();
                      onPick(dish);
                    }}
                  />
                </div>
              </li>
            ))}
          </ul>
          {lids.length > 0 && (
            <>
              <h3 className="mt-8 font-display text-xl font-bold">Not for you</h3>
              <ul className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-x-3 gap-y-3">
                {lids.map((f) => (
                  <li key={f.food} className="flex items-center gap-2.5 font-display leading-tight">
                    <span className="size-11 shrink-0"><Lid /></span>
                    <span className="min-w-0">
                      <span className="block font-semibold">{f.name}</span>
                      <span className="block text-sm font-semibold text-[#a3190f]">
                        {f.blocked === "allergen"
                          ? `Has ${f.blocked_by.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(" and ")}`
                          : `Not ${DIET_LABEL[taste.diet].toLowerCase()}`}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}
