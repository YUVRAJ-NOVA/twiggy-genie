"use client";

import { create } from "zustand";
import { auth } from "@/auth/client";
import type { Refusal } from "@/cart/api";
import type { Allergen, Diet, PlateDish } from "@/kitchen/api";
import { useTaste } from "@/kitchen/store";
import type { Order } from "@/order/api";
import type { App, Key } from "./api";
import { useProfile } from "./profile-keeper";

/** Something that Genie must not do before the person says yes. */
export type Question =
  | { about: "city"; to: string; km?: number; food?: string; what?: string; position?: { lat: number; lng: number } }
  | { about: "allergen"; allergen: Allergen }
  | { about: "diet"; to: Diet }
  | { about: "key"; key: Key }
  | { about: "app"; app: App }
  | { about: "new_cart"; dish: PlateDish; quantity: number; from: { id: string; name: string } }
  | { about: "refused"; refusal: Refusal; dish: PlateDish; insteadOf?: string }
  | { about: "empty_cart" }
  | { about: "cancel_order"; order: Order }
  | { about: "hold_order"; order: Order };

export const useQuestion = create<{ question: Question | null; ask: (question: Question | null) => void }>((set) => ({
  question: null,
  ask: (question) => set({ question }),
}));

const STRICTEST_FIRST: Diet[] = ["jain", "veg", "eggetarian", "nonveg"];
const isLooser = (a: Diet, b: Diet) => STRICTEST_FIRST.indexOf(a) > STRICTEST_FIRST.indexOf(b);

/** A slip of the finger may be undone without a question for this long. */
const SLIP = 6000;
const bannedAt = new Map<Allergen, number>();

/**
 * Every choice in the dock and the header goes through here.
 * Safer is instant. Giving something up from a saved profile is asked first.
 */
export function useChoices() {
  const signedIn = !!auth.useSession().data;
  const { data: profile } = useProfile();
  const ask = useQuestion((s) => s.ask);
  const { city, diet, avoid, setCity, setDiet, ban, allow } = useTaste();
  // While allergies are being asked for the first time, there is nothing to give up yet.
  const nothingSaved = !signedIn || (profile && !profile.allergens);

  return {
    toggleAllergen(allergen: Allergen) {
      if (!avoid.includes(allergen)) {
        bannedAt.set(allergen, Date.now());
        return ban(allergen);
      }
      const slip = Date.now() - (bannedAt.get(allergen) ?? 0) < SLIP && !profile?.allergens?.includes(allergen);
      if (nothingSaved || slip) allow(allergen);
      else ask({ about: "allergen", allergen });
    },
    chooseDiet(to: Diet) {
      if (nothingSaved || !isLooser(to, diet)) setDiet(to);
      else ask({ about: "diet", to });
    },
    /** From the city list: the person went there on purpose. Ask only if a profile would change. */
    chooseCity(to: string) {
      if (to === city) return;
      if (signedIn) ask({ about: "city", to });
      else setCity(to);
    },
    /** From a suggestion such as "Gulab jamun is in Bengaluru": always ask. */
    offerCity(to: string, why: { km?: number; food?: string; what?: string }) {
      ask({ about: "city", to, ...why });
    },
  };
}
