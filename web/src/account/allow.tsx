"use client";

import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { auth } from "@/auth/client";
import { Cable } from "./cable";
import { useProfile } from "./profile-keeper";
import { BigButton, Problem } from "./sheet";
import { SignIn, WhatIEat } from "./sign-in";

const host = (url: string | null) => {
  try {
    return new URL(url ?? "").hostname;
  } catch {
    return "";
  }
};
const ON_THIS_COMPUTER = /^(localhost|127\.0\.0\.1|\[::1\])$/;

/**
 * An AI app sent the person here. They sign in, say what they never eat, and allow the app or not.
 *
 * An app may call itself anything, so the big words are its address, which it cannot invent.
 */
export function Allow() {
  const query = useSearchParams();
  const client = query.get("client_id") ?? "";
  const { data: session, isPending } = auth.useSession();
  const profile = useProfile();
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<boolean | null>(null);
  const [problem, setProblem] = useState("");
  const about = useQuery({
    queryKey: ["app", client],
    enabled: !!session && !!client,
    staleTime: Infinity,
    queryFn: async () => (await auth.oauth2.publicClient({ query: { client_id: client } })).data ?? null,
  });

  if (!client || !query.get("sig")) return <Lost />;

  const goesTo = host(query.get("redirect_uri"));
  const here = ON_THIS_COMPUTER.test(goesTo);
  const app = host(client) || goesTo;
  const name = about.data?.client_name;

  async function say(accept: boolean) {
    setAnswer(accept);
    setProblem("");
    const { data, error } = await auth.oauth2.consent({ accept });
    if (data?.url) return window.location.assign(data.url);
    setAnswer(null);
    setProblem(error?.status === 429 ? "Too many tries. Wait a minute." : "This took too long. Go back to your app and connect again.");
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col justify-end gap-4 overflow-x-clip px-3 pt-3 sm:justify-center sm:gap-6 sm:pb-10">
      <div className="px-3">
        <div className="max-w-60 sm:max-w-80">
          <Cable connected={answer === true} />
        </div>
        <h1 className="mt-3 font-modak text-4xl leading-none text-balance break-words sm:mt-6 sm:text-5xl">{here ? "An app on this computer" : app} wants to order for you</h1>
      </div>
      <motion.div className="ticket px-5 pt-6" initial={{ y: 200 }} animate={{ y: 0 }} transition={{ type: "spring", stiffness: 220, damping: 24 }}>
        <ul className="space-y-2 text-lg leading-snug">
          <Can>Sees your diet, address and orders</Can>
          <Can>Fills your dabba and orders</Can>
          <Can not>Can never change your allergies</Can>
          <Can not>Never sees your password</Can>
        </ul>
        <p className="mt-3 rounded-2xl bg-[#f1ece2] px-4 py-3">
          {name && (
            <>
              It calls itself <b className="font-semibold">{name}</b>.{" "}
            </>
          )}
          {goesTo && goesTo !== app && !here && (
            <>
              Your answer goes to <b className="font-semibold">{goesTo}</b>.{" "}
            </>
          )}
          Allow it only if you just pressed Connect there.
        </p>
        <div className="mt-4 space-y-2">
          <Problem>{problem}</Problem>
          {session ? (
            <>
              <BigButton busy={answer !== null || !profile.data} onClick={() => void say(true)}>
                {answer ? "One moment…" : "Allow"}
              </BigButton>
              <button type="button" disabled={answer !== null} onClick={() => void say(false)} className="focus-ring min-h-13 w-full cursor-pointer rounded-full border-2 border-coal px-6 font-display text-lg font-semibold disabled:opacity-60">
                No
              </button>
              <p className="pt-1 text-center text-coal/75">
                {session.user.email}{" "}
                <button type="button" onClick={() => void auth.signOut()} className="focus-ring min-h-11 cursor-pointer rounded font-semibold underline underline-offset-4">
                  Not you?
                </button>
              </p>
            </>
          ) : (
            <BigButton busy={isPending} onClick={() => setAsking(true)}>
              Sign in
            </BigButton>
          )}
        </div>
      </motion.div>
      {!session && asking && <SignIn onClose={() => setAsking(false)} />}
      {/* An app must not order before Twiggy knows what is dangerous for this person. */}
      {session && profile.data && !profile.data.allergens && <WhatIEat onDone={() => void profile.refetch()} />}
    </div>
  );
}

function Can({ not, children }: { not?: boolean; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-3">
      <svg viewBox="0 0 24 24" aria-hidden="true" className="mt-0.5 size-6 shrink-0">
        <circle cx="12" cy="12" r="12" fill={not ? "#b3231a" : "#12803c"} />
        <path d={not ? "M8 8l8 8M16 8l-8 8" : "M7 12.5l3.5 3.5L17 9"} fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {children}
    </li>
  );
}

function Lost() {
  return (
    <div className="mx-auto grid min-h-dvh max-w-md content-center gap-5 px-6 text-center">
      <h1 className="font-modak text-5xl leading-none text-balance">Start from your AI app</h1>
      <Link href="/me" className="focus-ring grid min-h-13 place-items-center rounded-full bg-coal px-7 font-display text-lg font-semibold text-white">
        Show me how
      </Link>
    </div>
  );
}
