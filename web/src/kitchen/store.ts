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
  /** Safer choices that the server has not confirmed yet. They survive a refresh or a lost connection. */
  unsaved: { avoid: Allergen[]; diet: Diet | null };
  setCity: (city: string) => void;
  setDiet: (diet: Diet) => void;
  setSpice: (spice: number) => void;
  ban: (allergen: Allergen) => void;
  allow: (allergen: Allergen) => void;
  saved: (what: { avoid: Allergen[]; diet: Diet | null }) => void;
  /** Takes over a saved profile. An allergy chosen just before signing in is never lost. */
  adopt: (owner: string, saved: { city: string | null; diet: Diet | null; allergens: Allergen[] | null }) => void;
  forget: () => void;
};

const START = { city: "Bengaluru", diet: "nonveg", avoid: [] as Allergen[], spice: 2, owner: null } as const;
const nothing = () => ({ avoid: [] as Allergen[], diet: null });

/** Remembered in this browser, so nobody has to repeat an allergy after a refresh. */
export const useTaste = create<Taste>()(
  persist(
    (set) => ({
      ...START,
      avoid: [],
      unsaved: nothing(),
      setCity: (city) => set({ city }),
      setDiet: (diet) => set((s) => ({ diet, unsaved: { ...s.unsaved, diet } })),
      setSpice: (spice) => set({ spice }),
      ban: (allergen) =>
        set((s) => ({
          avoid: [...s.avoid.filter((a) => a !== allergen), allergen],
          unsaved: { ...s.unsaved, avoid: [...s.unsaved.avoid.filter((a) => a !== allergen), allergen] },
        })),
      allow: (allergen) =>
        set((s) => ({
          avoid: s.avoid.filter((a) => a !== allergen),
          unsaved: { ...s.unsaved, avoid: s.unsaved.avoid.filter((a) => a !== allergen) },
        })),
      saved: (what) =>
        set((s) => ({
          unsaved: {
            avoid: s.unsaved.avoid.filter((a) => !what.avoid.includes(a)),
            diet: s.unsaved.diet === what.diet ? null : s.unsaved.diet,
          },
        })),
      adopt: (owner, saved) =>
        set((s) => {
          // Choices of a stranger who used this browser before must not end up in this profile.
          const mine = s.owner === null || s.owner === owner ? s : { ...START, unsaved: nothing() };
          // Not confirmed yet: this person is still choosing, so leave the choices alone.
          if (!saved.allergens) return { owner, city: saved.city ?? mine.city, avoid: mine.avoid, diet: mine.diet };
          const extra = (mine.owner === null ? mine.avoid : mine.unsaved.avoid).filter((a) => !saved.allergens!.includes(a));
          const diet = mine.owner === owner && mine.unsaved.diet !== saved.diet ? mine.unsaved.diet : null;
          return {
            owner,
            city: saved.city ?? mine.city,
            diet: diet ?? saved.diet ?? mine.diet,
            avoid: ALLERGENS.filter((a) => saved.allergens!.includes(a) || extra.includes(a)),
            unsaved: { avoid: extra, diet },
          };
        }),
      forget: () => set({ ...START, avoid: [], unsaved: nothing() }),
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
