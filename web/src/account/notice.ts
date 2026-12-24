import { create } from "zustand";

type Notice = { text: string; action?: { label: string; run: () => void } } | null;

/** One line at the top of the page, for things that need attention but no answer. */
export const useNotice = create<{ notice: Notice; tell: (notice: Notice) => void }>((set) => ({
  notice: null,
  tell: (notice) => set({ notice }),
}));
