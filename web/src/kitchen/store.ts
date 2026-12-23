import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Allergen, Diet } from "./api";

type Taste = {
  city: string;
  diet: Diet;
  avoid: Allergen[];
  spice: number;
  setCity: (city: string) => void;
  setDiet: (diet: Diet) => void;
  setSpice: (spice: number) => void;
  toggle: (allergen: Allergen) => void;
};

/** Remembered in this browser, so nobody has to repeat an allergy after a refresh. */
export const useTaste = create<Taste>()(
  persist(
    (set) => ({
      city: "Bengaluru",
      diet: "nonveg",
      avoid: [],
      spice: 2,
      setCity: (city) => set({ city }),
      setDiet: (diet) => set({ diet }),
      setSpice: (spice) => set({ spice }),
      toggle: (allergen) =>
        set((s) => ({
          avoid: s.avoid.includes(allergen)
            ? s.avoid.filter((a) => a !== allergen)
            : [...s.avoid, allergen],
        })),
    }),
    { name: "genie-taste", version: 1, skipHydration: true },
  ),
);
