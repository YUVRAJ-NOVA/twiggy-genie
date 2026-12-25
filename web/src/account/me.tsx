"use client";

import { useState } from "react";
import { auth } from "@/auth/client";
import { Dock } from "@/kitchen/dock";
import { Orders } from "@/order/history";
import { useTaste } from "@/kitchen/store";
import { type Profile } from "./api";
import { Header } from "./header";
import { Keys } from "./keys";
import { DeleteAccount, useSignOut } from "./leave";
import { Part } from "./part";
import { useProfile } from "./profile-keeper";
import { History, NewPassword } from "./safety";
import { BigButton, Problem } from "./sheet";
import { SignIn, WhatIEat } from "./sign-in";
import { useSave } from "./use-save";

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

function Place({ profile }: { profile: Profile }) {
  const { save, findMe, problem, busy } = useSave();
  const [address, setAddress] = useState(profile.address ?? "");
  const changed = address.trim() !== (profile.address ?? "");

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
  const [open, setOpen] = useState<"password" | "delete" | null>(null);
  const signOut = useSignOut();
  const close = () => setOpen(null);
  const plain = "focus-ring min-h-11 cursor-pointer rounded-full border-2 border-white/30 px-5 transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c]";
  return (
    <Part title="Account">
      <div className="flex flex-wrap gap-2 font-display font-semibold">
        <button type="button" onClick={() => setOpen("password")} className={plain}>
          Change password
        </button>
        <button type="button" onClick={signOut} className={plain}>
          Sign out
        </button>
        <button type="button" onClick={() => setOpen("delete")} className="focus-ring min-h-11 cursor-pointer rounded-full px-5 text-[#ff8f82] underline underline-offset-4">
          Delete my account
        </button>
      </div>
      {open === "password" && <NewPassword onClose={close} />}
      {open === "delete" && <DeleteAccount onClose={close} />}
    </Part>
  );
}
