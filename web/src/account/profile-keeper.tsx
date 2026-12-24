"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { auth } from "@/auth/client";
import type { Taste } from "@/kitchen/api";
import { useRemembered, useTaste } from "@/kitchen/store";
import { getProfile, Refused, saveProfile } from "./api";
import { useNotice } from "./notice";

/** The signed-in person's profile, or nothing. Coming back to this tab checks for changes. */
export function useProfile() {
  const ready = useRemembered();
  const id = auth.useSession().data?.user.id;
  return useQuery({
    queryKey: ["me", id],
    enabled: ready && !!id,
    queryFn: getProfile,
    staleTime: 5000,
    refetchOnWindowFocus: true,
  });
}

/** Everything the kitchen must know to choose for this person. */
export function useMyTaste(): Taste {
  const { city, diet, avoid } = useTaste();
  const { data } = useProfile();
  const known = data?.city === city && data.lat !== null && data.lng !== null;
  // Four decimals are about ten metres.
  return { city, diet, avoid, home: known ? `${data.lat!.toFixed(4)},${data.lng!.toFixed(4)}` : undefined };
}

/** Set just before signing out on purpose, so it is not reported as a surprise. */
export const signingOut = { now: false };

/** Keeps this browser and the saved profile the same. */
export function ProfileKeeper() {
  const client = useQueryClient();
  const ready = useRemembered();
  const { data: session, isPending, error } = auth.useSession();
  const id = session?.user.id;
  const { data: profile } = useProfile();
  const { notice, tell } = useNotice();
  const { owner, unsaved } = useTaste();

  useEffect(() => {
    void useTaste.persist.rehydrate();
    // Another tab of this browser changed something.
    const follow = (e: StorageEvent) => e.key === "genie-taste" && void useTaste.persist.rehydrate();
    window.addEventListener("storage", follow);
    return () => window.removeEventListener("storage", follow);
  }, []);

  useEffect(() => {
    if (id && profile) useTaste.getState().adopt(id, profile);
  }, [id, profile]);

  const [attempt, setAttempt] = useState(0);
  const waiting = !!profile?.allergens && owner === id && (unsaved.avoid.length > 0 || unsaved.diet !== null);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(async () => {
      try {
        const now = await saveProfile({
          ...(unsaved.avoid.length > 0 && { allergens: unsaved.avoid }),
          ...(unsaved.diet && { diet: unsaved.diet }),
        });
        useTaste.getState().saved(unsaved);
        client.setQueryData(["me", id], now);
        client.invalidateQueries({ queryKey: ["history", id] });
        tell(null);
      } catch (e) {
        if (e instanceof Refused && e.status === 409) {
          // Another device chose a stricter diet meanwhile. The stricter one stays.
          useTaste.getState().saved({ avoid: [], diet: unsaved.diet });
          client.invalidateQueries({ queryKey: ["me", id] });
          return tell({ text: e.message });
        }
        tell({ text: "Your last change is not saved", action: { label: "Try again", run: () => setAttempt((n) => n + 1) } });
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [waiting, unsaved, attempt, client, id, tell]);

  // Signed out elsewhere, or the login ended. The next person must not see these allergies, and
  // this person must know that Genie no longer watches out for them.
  const ended = ready && !isPending && !error && !session && owner !== null;
  useEffect(() => {
    if (!ended) return;
    useTaste.getState().forget();
    if (!signingOut.now) tell({ text: "You are signed out, so your allergies are not used now" });
    signingOut.now = false;
  }, [ended, tell]);

  // Whoever uses this browser next finds nothing of this person in its memory.
  useEffect(() => {
    if (!id) return;
    return () => {
      for (const what of ["me", "keys", "history", "cart", "orders"]) client.removeQueries({ queryKey: [what, id] });
    };
  }, [client, id]);

  if (!notice) return null;
  return (
    <div role="alert" className="fixed inset-x-0 top-3 z-50 mx-auto flex w-fit max-w-[92vw] items-center gap-3 rounded-2xl bg-[#d9261c] py-2 pr-2 pl-4 font-display font-semibold text-white shadow-[0_8px_30px_#0008]">
      {notice.text}
      <button
        type="button"
        onClick={() => {
          tell(null);
          notice.action?.run();
        }}
        className="focus-ring min-h-11 cursor-pointer rounded-xl bg-white px-4 whitespace-nowrap text-[#b3231a]"
      >
        {notice.action?.label ?? "OK"}
      </button>
    </div>
  );
}
