"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { auth } from "@/auth/client";
import type { Taste } from "@/kitchen/api";
import { useRemembered, useTaste } from "@/kitchen/store";
import { getProfile, saveProfile, type Profile } from "./api";

/** What the dock says that the saved profile does not know yet. */
function unsaved(saved: Profile): Partial<Profile> {
  const { city, diet, avoid } = useTaste.getState();
  // Until someone has confirmed their allergies, nothing is saved on their behalf.
  if (!saved.allergens) return {};
  return {
    ...(city !== saved.city && { city }),
    ...(diet !== saved.diet && { diet }),
    ...([...avoid].sort().join() !== [...saved.allergens].sort().join() && { allergens: avoid }),
  };
}

/** The signed-in person's profile, or nothing. */
export function useProfile() {
  const ready = useRemembered();
  const id = auth.useSession().data?.user.id;
  return useQuery({ queryKey: ["me", id], enabled: ready && !!id, queryFn: getProfile, staleTime: Infinity });
}

/** Everything the kitchen must know to choose for this person. */
export function useMyTaste(): Taste {
  const { city, diet, avoid } = useTaste();
  const { data } = useProfile();
  const known = data?.city === city && data.lat !== null && data.lng !== null;
  // Four decimals are about ten metres.
  return { city, diet, avoid, home: known ? `${data.lat!.toFixed(4)},${data.lng!.toFixed(4)}` : undefined };
}

/** Keeps the choices in the dock and the saved profile the same. */
export function ProfileKeeper() {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const { data: profile } = useProfile();
  const loaded = !!profile;
  const [failed, setFailed] = useState(false);
  const save = useRef<() => void>(() => {});

  useEffect(() => void useTaste.persist.rehydrate(), []);

  useEffect(() => {
    if (!id || !loaded) return;
    const known = () => client.getQueryData<Profile>(["me", id])!;
    let timer: ReturnType<typeof setTimeout> | undefined;

    save.current = async () => {
      const change = unsaved(known());
      try {
        if (Object.keys(change).length) client.setQueryData(["me", id], await saveProfile(change));
        setFailed(false);
      } catch {
        setFailed(true);
      }
    };

    // The first time after signing in this also adds allergies that were chosen before it.
    useTaste.getState().adopt(id, known());
    const later = () => {
      clearTimeout(timer);
      timer = setTimeout(() => save.current(), 300);
    };
    later();
    const stop = useTaste.subscribe((now) => now.owner === id && later());
    return () => {
      clearTimeout(timer);
      stop();
    };
  }, [client, id, loaded]);

  if (!failed) return null;
  return (
    <div role="alert" className="fixed inset-x-0 top-3 z-50 mx-auto flex w-fit max-w-[92vw] items-center gap-3 rounded-2xl bg-[#d9261c] py-2 pr-2 pl-4 font-display font-semibold text-white shadow-[0_8px_30px_#0008]">
      Your last change is not saved
      <button type="button" onClick={() => save.current()} className="focus-ring min-h-11 cursor-pointer rounded-xl bg-white px-4 text-[#b3231a]">
        Try again
      </button>
    </div>
  );
}
