"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { auth } from "@/auth/client";
import { Refused, saveProfile, type ProfileChange } from "./api";
import { useQuestion } from "./choices";

/** Saves a change of the profile from any page. */
export function useSave() {
  const ask = useQuestion((s) => s.ask);
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(change: ProfileChange) {
    setBusy(true);
    setProblem("");
    try {
      client.setQueryData(["me", id], await saveProfile(change));
      return true;
    } catch (e) {
      const { lat, lng } = change;
      if (e instanceof Refused && e.nearestCity && lat != null && lng != null) {
        ask({ about: "city", to: e.nearestCity, position: { lat, lng } });
        return false;
      }
      setProblem(e instanceof Refused ? e.message : "Could not save this. Try again.");
      return false;
    } finally {
      setBusy(false);
    }
  }
  function findMe() {
    setProblem("");
    return new Promise<boolean>((done) =>
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => done(save({ lat: coords.latitude, lng: coords.longitude })),
        () => {
          setProblem("Your browser did not share your location.");
          done(false);
        },
        { timeout: 10_000, maximumAge: 60_000 },
      ),
    );
  }
  return { save, findMe, problem, busy };
}
