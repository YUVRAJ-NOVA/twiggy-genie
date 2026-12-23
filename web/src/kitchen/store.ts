import { useSyncExternalStore } from "react";
import { create } from "zustand";
import { persist } from "zustand/middleware";
import { ALLERGENS, type Allergen, type Diet } from "./api";

type Taste = {
  city: string;
  diet: Diet;
  avoid: Allergen[];
  spice: number;
  /** Whose profile this is a copy of. Empty for someone who is not signed in. */
  owner: string | null;
  setCity: (city: string) => void;
  setDiet: (diet: Diet) => void;
  setSpice: (spice: number) => void;
  toggle: (allergen: Allergen) => void;
  /** Takes over a saved profile. An allergy chosen just before signing in is never lost. */
  adopt: (owner: string, saved: { city: string | null; diet: Diet | null; allergens: Allergen[] | null }) => void;
  forget: () => void;
};

const START = { city: "Bengaluru", diet: "nonveg", avoid: [] as Allergen[], spice: 2, owner: null } as const;

/** Remembered in this browser, so nobody has to repeat an allergy after a refresh. */
export const useTaste = create<Taste>()(
  persist(
    (set) => ({
      ...START,
      avoid: [],
      setCity: (city) => set({ city }),
      setDiet: (diet) => set({ diet }),
      setSpice: (spice) => set({ spice }),
      toggle: (allergen) =>
        set((s) => ({
          avoid: s.avoid.includes(allergen)
            ? s.avoid.filter((a) => a !== allergen)
            : [...s.avoid, allergen],
        })),
      adopt: (owner, saved) =>
        set((s) => {
          const theirs = saved.allergens ?? [];
          const mine = owner === s.owner ? [] : s.avoid;
          return {
            owner,
            city: saved.city ?? s.city,
            diet: saved.diet ?? s.diet,
            avoid: ALLERGENS.filter((a) => theirs.includes(a) || mine.includes(a) || (!saved.allergens && s.avoid.includes(a))),
          };
        }),
      forget: () => set({ ...START, avoid: [] }),
    }),
    { name: "genie-taste", version: 1, skipHydration: true },
  ),
);

const subscribe = (done: () => void) => useTaste.persist.onFinishHydration(done);

/** False on the server and during the first paint: saved choices exist only in the browser. */
export const useRemembered = () =>
  useSyncExternalStore(
    subscribe,
    () => useTaste.persist.hasHydrated(),
    () => false,
  );
