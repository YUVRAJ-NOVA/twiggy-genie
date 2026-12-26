"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { create } from "zustand";
import { Refused } from "@/account/api";
import { useQuestion } from "@/account/choices";
import { useNotice } from "@/account/notice";
import { useProfile } from "@/account/profile-keeper";
import { auth } from "@/auth/client";
import type { PlateDish } from "@/kitchen/api";
import { getCart, putDish, refusalSchema, type Cart, type Line, type PutOptions } from "./api";

export const useCartUi = create<{
  open: boolean;
  setOpen: (open: boolean) => void;
  bill: boolean;
  setBill: (bill: boolean) => void;
  /** Chosen before signing in. It goes into the cart as soon as we know who this is. */
  waiting: PlateDish | null;
  wait: (dish: PlateDish | null) => void;
}>((set) => ({
  open: false,
  setOpen: (open) => set({ open }),
  bill: false,
  setBill: (bill) => set({ bill }),
  waiting: null,
  wait: (waiting) => set({ waiting }),
}));

/** A new allergy, diet, city, address or budget changes the answer, so it is part of the key. */
function useCartKey() {
  const id = auth.useSession().data?.user.id;
  const { data: me } = useProfile();
  const known = id && me?.allergens ? [me.diet, me.allergens, me.city, me.budget, me.lat, me.lng] : null;
  return { id, known, key: ["cart", id, known] };
}

export function useCart(): Cart | undefined {
  const { id, known, key } = useCartKey();
  const { data } = useQuery({
    queryKey: key,
    enabled: !!known,
    queryFn: getCart,
    staleTime: 2000,
    refetchOnWindowFocus: true,
    // Changes arrive by themselves, see order/live.ts. This is only for a broken line.
    refetchInterval: () => (sending > 0 ? false : 60_000),
    // Never the cart of whoever was signed in before.
    placeholderData: (old, before) => (before?.queryKey[1] === id ? old : undefined),
  });
  return known ? data : undefined;
}

/** Shown for a moment to someone who just signed in, until the real cart is here. */
const NEW: Cart = {
  version: 0,
  restaurant: null,
  lines: [],
  count: 0,
  total: 0,
  minutes: null,
  budget: null,
  over_budget_by: 0,
  only_this_order: { diet: null, avoid: [] },
  can_order: false,
  changing: null,
  party: null,
  more: [],
};

/** What the cart will look like, shown while the server is still checking. */
function guess(cart: Cart, dish: PlateDish, quantity: number, insteadOf?: string): Cart {
  const { id, restaurant, ...rest } = dish;
  // The dishes of friends are theirs, also if it is the same dish.
  const old = cart.lines.find((l) => l.dish_id === id && !l.eater);
  const line: Line = old
    ? { ...old, quantity }
    : { ...rest, dish_id: id, eater: null, quantity, added_by: "website", problems: [], instead: [] };
  const lines = (old ? cart.lines.map((l) => (l === old ? line : l)) : [...cart.lines, line]).filter(
    (l) => (l.dish_id !== insteadOf || l.eater) && l.quantity > 0,
  );
  const good = lines.filter((l) => !l.problems.length);
  const total = good.reduce((sum, l) => sum + l.price * l.quantity, 0);
  return {
    ...cart,
    lines,
    restaurant: lines.length || cart.changing ? (cart.restaurant ?? { id: "", name: restaurant, city: "" }) : null,
    count: lines.reduce((sum, l) => sum + l.quantity, 0),
    total,
    minutes: good.length ? Math.max(...good.map((l) => l.minutes)) : null,
    over_budget_by: cart.budget === null ? 0 : Math.max(0, total - cart.budget),
    more: cart.more.filter((m) => !lines.some((l) => l.food === m.food)),
  };
}

// Requests go out one after the other. Of many quick taps on "+", only the last one is sent.
const LOST = "Your dabba was not changed. Check your internet";
let line: Promise<unknown> = Promise.resolve();
let sending = 0;
const wanted = new Map<string, number>();

export const isSending = () => sending > 0;

/** Waits until every tap has reached the server. */
export const allSent = () => line;

/** Returns true if the dish is in the cart. Otherwise a card has already said why not. */
export function usePutDish() {
  const client = useQueryClient();
  const { key, known } = useCartKey();
  const { ask } = useQuestion();
  const { tell } = useNotice();
  const { wait } = useCartUi();

  return async (dish: PlateDish, quantity: number, options: PutOptions = {}): Promise<boolean> => {
    if (!known) {
      wait(dish);
      return false;
    }
    await client.cancelQueries({ queryKey: ["cart"] });
    const now = client.getQueryData<Cart>(key) ?? NEW;
    const elsewhere = !!now.restaurant && !now.lines.some((l) => l.dish_id === dish.id) && now.restaurant.name !== dish.restaurant;
    if (!elsewhere) client.setQueryData(key, guess(now, dish, quantity, options.insteadOf));

    wanted.set(dish.id, quantity);
    sending += 1;
    const turn = line.then(async () => {
      let answer: Cart | undefined;
      try {
        if (wanted.get(dish.id) !== quantity) return true;
        answer = await putDish(dish.id, quantity, options);
        if (useNotice.getState().notice?.text === LOST) tell(null);
        return true;
      } catch (e) {
        const refusal = e instanceof Refused ? refusalSchema.safeParse(e.body).data : undefined;
        if (refusal?.reason === "other_restaurant" && refusal.restaurant) {
          ask({ about: "new_cart", dish, quantity, from: refusal.restaurant });
        } else if (refusal) {
          ask({ about: "refused", refusal, dish, insteadOf: options.insteadOf });
        } else {
          tell({ text: LOST });
        }
        return false;
      } finally {
        sending -= 1;
        // An older answer must not overwrite a newer tap.
        if (sending === 0 && answer) client.setQueryData(key, answer);
        else if (sending === 0) void client.invalidateQueries({ queryKey: ["cart"] });
      }
    });
    line = turn;
    return turn;
  };
}

/** For everything that changes the cart in another way, such as a party. */
export function useCartChange() {
  const client = useQueryClient();
  const { key } = useCartKey();
  return async (change: Promise<Cart>) => client.setQueryData(key, await change);
}

/** A line of the cart as a dish, so it can be sent again with another quantity. */
export const asDish = ({ dish_id, ...line }: Line, cart: Cart): PlateDish => ({
  ...line,
  id: dish_id,
  restaurant: cart.restaurant?.name ?? "",
  rating: 0,
});
