"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { auth } from "@/auth/client";
import { getCities } from "@/kitchen/api";
import { useTaste } from "@/kitchen/store";
import { useChoices } from "./choices";
import { SignIn } from "./sign-in";

export function Header() {
  const city = useTaste((s) => s.city);
  const { chooseCity } = useChoices();
  const cities = useQuery({ queryKey: ["cities"], queryFn: getCities, staleTime: Infinity });
  const { data: session, isPending } = auth.useSession();
  const [asking, setAsking] = useState(false);

  return (
    <header className="relative z-10 flex items-center justify-between gap-3 px-4 pt-3 sm:px-8 sm:pt-5">
      <Link href="/" className="focus-ring rounded-xl font-modak leading-none">
        <span className="block pl-0.5 text-lg leading-[.8] sm:text-2xl sm:leading-[.8]">Twiggy </span>
        <span className="block text-4xl leading-[.85] sm:text-5xl sm:leading-[.85]">Genie</span>
      </Link>
      <div className="flex min-w-0 items-center gap-2 font-display font-semibold">
        <label className="min-w-0">
          <span className="sr-only">City</span>
          <select
            value={city}
            onChange={(e) => chooseCity(e.target.value)}
            className="focus-ring min-h-11 w-full cursor-pointer rounded-full bg-white px-3 text-ellipsis text-coal min-[360px]:px-4"
          >
            {(cities.data ?? [city]).map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        {session ? (
          <Link
            href="/me"
            aria-label="My account"
            className="focus-ring grid size-11 place-items-center rounded-full bg-coal text-xl text-[#ffc72c] uppercase transition-transform hover:scale-110"
          >
            {session.user.name.trim()[0]}
          </Link>
        ) : (
          <button
            type="button"
            onClick={() => setAsking(true)}
            className={`focus-ring min-h-11 cursor-pointer rounded-full bg-coal px-4 whitespace-nowrap text-white ${isPending ? "invisible" : ""}`}
          >
            Sign in
          </button>
        )}
      </div>
      {asking && <SignIn onClose={() => setAsking(false)} />}
    </header>
  );
}
