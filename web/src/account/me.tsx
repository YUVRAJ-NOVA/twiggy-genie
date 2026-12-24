"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { auth } from "@/auth/client";
import { Dock } from "@/kitchen/dock";
import { Orders } from "@/order/history";
import { useTaste } from "@/kitchen/store";
import { Refused, saveProfile, type Profile, type ProfileChange } from "./api";
import { Header } from "./header";
import { Keys } from "./keys";
import { useQuestion } from "./choices";
import { Part } from "./part";
import { signingOut, useProfile } from "./profile-keeper";
import { History, NewPassword } from "./safety";
import { BigButton, Field, Problem, Sheet } from "./sheet";
import { SignIn, WhatIEat } from "./sign-in";

export function Me() {
  const { data: session, isPending } = auth.useSession();
  const profile = useProfile();
  const spice = useTaste((s) => s.spice);
  const [asking, setAsking] = useState(false);
  const [later, setLater] = useState(false);

  return (
    <div data-heat={spice} className="kitchen flex min-h-svh flex-col">
      <Header />
      <h1 className="px-4 pt-10 pb-8 font-modak text-[clamp(4rem,15vw,11rem)] leading-[.8] break-words sm:px-8">
        {session ? session.user.name.trim().split(/\s+/)[0] : "Namaste!"}
      </h1>
      <main className="flex-1 bg-coal px-4 pt-10 pb-48 text-white sm:px-8">
        <div className="mx-auto max-w-6xl">
          {!session && !isPending && (
            <div className="max-w-xs">
              <BigButton onClick={() => setAsking(true)} style={{ background: "#ffc72c", color: "#1d1410" }}>
                Sign in
              </BigButton>
            </div>
          )}
          {profile.isError && (
            <button type="button" onClick={() => profile.refetch()} className="focus-ring min-h-11 cursor-pointer rounded font-display text-xl font-semibold underline underline-offset-4">
              Kitchen is offline. Try again
            </button>
          )}
          {session && profile.data && (
            <div className="grid gap-x-16 gap-y-14 lg:grid-cols-2">
              <div className="empty:hidden lg:col-span-2">
                <Orders />
              </div>
              <Place key={`${profile.data.city} ${profile.data.address}`} profile={profile.data} />
              <Budget key={profile.data.budget} profile={profile.data} />
              <Keys />
              <History />
              <Account />
            </div>
          )}
        </div>
      </main>
      {session && <Dock />}
      {asking && <SignIn onClose={() => setAsking(false)} />}
      {profile.data && !profile.data.allergens && !later && !asking && <WhatIEat onDone={() => setLater(true)} />}
    </div>
  );
}

function useSave() {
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
  return { save, problem, setProblem, busy };
}

function Place({ profile }: { profile: Profile }) {
  const { save, problem, setProblem, busy } = useSave();
  const [address, setAddress] = useState(profile.address ?? "");
  const changed = address.trim() !== (profile.address ?? "");

  function findMe() {
    setProblem("");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => save({ lat: coords.latitude, lng: coords.longitude }),
      () => setProblem("Your browser did not share your location."),
      { timeout: 10_000, maximumAge: 60_000 },
    );
  }

  return (
    <Part title={`Bring it here, in ${profile.city ?? "my city"}`}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save({ address: address.trim() || null });
        }}
        className="space-y-3"
      >
        <textarea
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          maxLength={300}
          rows={3}
          aria-label="Address"
          autoComplete="street-address"
          placeholder="Flat, building, street"
          className="focus-ring block w-full resize-none rounded-3xl bg-white p-5 text-lg text-coal placeholder:text-coal/55"
        />
        <div className="flex flex-wrap items-center gap-2 font-display font-semibold">
          {changed && (
            <button type="submit" disabled={busy} className="focus-ring min-h-11 cursor-pointer rounded-full bg-[#ffc72c] px-5 text-coal disabled:opacity-60">
              Save
            </button>
          )}
          <button
            type="button"
            onClick={profile.lat === null ? findMe : () => save({ lat: null, lng: null })}
            disabled={busy}
            className="focus-ring min-h-11 cursor-pointer rounded-full border-2 border-white/30 px-5 transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c]"
          >
            {profile.lat === null ? "Use my location" : "Forget my location"}
          </button>
          <span className="font-medium text-white/65">
            {profile.lat === null ? "Delivery times are from the city centre" : "Delivery times are from your door"}
          </span>
        </div>
        <Problem>{problem}</Problem>
      </form>
    </Part>
  );
}

const LEAST = 100;
const MOST = 2000;

function Budget({ profile }: { profile: Profile }) {
  const { save, problem } = useSave();
  const [value, setValue] = useState(profile.budget);
  const done = () => value !== profile.budget && save({ budget: value });
  return (
    <Part title="I usually spend up to">
      <output className="block font-modak text-8xl leading-none text-[#ffc72c] tabular-nums">{value === null ? "₹?" : `₹${value}`}</output>
      <input
        type="range"
        aria-label="Usual budget in rupees"
        min={LEAST}
        max={Math.max(MOST, profile.budget ?? 0)}
        step={50}
        value={value ?? 500}
        onChange={(e) => setValue(Number(e.target.value))}
        onPointerUp={done}
        onKeyUp={done}
        onBlur={done}
        className="focus-ring mt-4 h-11 w-full cursor-pointer accent-[#ffc72c]"
      />
      <p className="font-display text-lg font-medium text-white/65">for a whole order</p>
      <Problem>{problem}</Problem>
    </Part>
  );
}

function Account() {
  const router = useRouter();
  const forget = useTaste((s) => s.forget);
  const [sure, setSure] = useState(false);
  const [changing, setChanging] = useState(false);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  function gone() {
    signingOut.now = false;
    // Allergies are private. The next person at this computer must not see them.
    forget();
    router.push("/");
  }

  return (
    <Part title="Account">
      <div className="flex flex-wrap gap-2 font-display font-semibold">
        <button
          type="button"
          onClick={() => setChanging(true)}
          className="focus-ring min-h-11 cursor-pointer rounded-full border-2 border-white/30 px-5 transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c]"
        >
          Change password
        </button>
        <button
          type="button"
          onClick={async () => {
            signingOut.now = true;
            const { error } = await auth.signOut();
            if (!error) gone();
            else signingOut.now = false;
          }}
          className="focus-ring min-h-11 cursor-pointer rounded-full border-2 border-white/30 px-5 transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c]"
        >
          Sign out
        </button>
        <button type="button" onClick={() => setSure(true)} className="focus-ring min-h-11 cursor-pointer rounded-full px-5 text-[#ff8f82] underline underline-offset-4">
          Delete my account
        </button>
      </div>
      {changing && <NewPassword onClose={() => setChanging(false)} />}
      {sure && (
        <Sheet label="Delete my account" onClose={() => setSure(false)}>
          <h2 className="pr-10 font-modak text-4xl leading-none">Really go?</h2>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              setProblem("");
              const password = String(new FormData(e.currentTarget).get("password"));
              signingOut.now = true;
              const { error } = await auth.deleteUser({ password });
              if (error) signingOut.now = false;
              setBusy(false);
              if (error) setProblem(error.code === "INVALID_PASSWORD" ? "The password is wrong." : "That did not work. Try again.");
              else gone();
            }}
            className="mt-4 space-y-4"
          >
            <p>Your profile, keys, dabba and orders are deleted. Nobody can bring them back.</p>
            <Field label="Password" name="password" type="password" autoComplete="current-password" />
            <Problem>{problem}</Problem>
            <BigButton type="submit" busy={busy} style={{ background: "#b3231a" }}>
              Delete everything
            </BigButton>
          </form>
        </Sheet>
      )}
    </Part>
  );
}
