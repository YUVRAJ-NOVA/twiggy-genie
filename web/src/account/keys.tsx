"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { auth } from "@/auth/client";
import { getApps, getKeys, makeKey, Refused, type NewKey } from "./api";
import { ASSISTANTS } from "./assistants";
import { useQuestion } from "./choices";
import { ConnectApp, ShowKey } from "./connect";
import { Part } from "./part";
import { Problem } from "./sheet";

const DAYS = 90;

const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export function Keys() {
  return (
    <Part title="Order from my AI app">
      <KeyList />
    </Part>
  );
}

/** Every AI app that may order for this person. Each can be stopped without touching the others. */
export function KeyList() {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const [opened, setOpened] = useState<{ name: string; before: string[] } | null>(null);
  const [fresh, setFresh] = useState<NewKey | null>(null);
  // While someone is connecting an app in another tab, look if it has arrived.
  const apps = useQuery({ queryKey: ["apps", id], enabled: !!id, queryFn: getApps, refetchInterval: opened ? 4000 : false, refetchOnWindowFocus: true });
  const keys = useQuery({ queryKey: ["keys", id], enabled: !!id, queryFn: getKeys });
  const ask = useQuestion((s) => s.ask);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function make() {
    setBusy(true);
    setProblem("");
    try {
      setFresh(await makeKey("My key", DAYS));
    } catch (e) {
      setProblem(e instanceof Refused ? e.message : "That did not work. Try again.");
    }
    setBusy(false);
    client.invalidateQueries({ queryKey: ["keys", id] });
    client.invalidateQueries({ queryKey: ["history", id] });
  }

  return (
    <div>
      <ul className="mb-5 space-y-2 empty:hidden">
        {apps.data?.map((a) => (
          <Row
            key={a.id}
            name={a.name}
            about={a.last_used_at ? `used ${day(a.last_used_at)}` : "not used yet"}
            label={`Disconnect ${a.name}`}
            onRemove={() => ask({ about: "app", app: a })}
          />
        ))}
        {keys.data?.map((k) => (
          <Row
            key={k.id}
            name={k.name}
            about={`ends in ${k.ending} · ${k.last_used_at ? `used ${day(k.last_used_at)}` : "not used yet"}${k.expires_at ? ` · works until ${day(k.expires_at)}` : ""}`}
            label={`Remove the ${k.name} key that ends in ${k.ending}`}
            onRemove={() => ask({ about: "key", key: k })}
          />
        ))}
      </ul>
      {(keys.isError || apps.isError) && (
        <button
          type="button"
          onClick={() => void Promise.all([keys.refetch(), apps.refetch()])}
          className="focus-ring mb-3 min-h-11 cursor-pointer rounded font-display font-semibold underline underline-offset-4"
        >
          Could not load your AI apps. Try again
        </button>
      )}
      <ul className="grid grid-cols-3 gap-2 rounded-3xl bg-white/8 p-2">
        {Object.keys(ASSISTANTS).map((name) => (
          <li key={name}>
            <button
              type="button"
              onClick={() => setOpened({ name, before: apps.data?.map((a) => a.id) ?? [] })}
              aria-label={`Connect ${name}`}
              className="focus-ring group grid w-full cursor-pointer justify-items-center gap-2 rounded-2xl px-1 py-3 font-display text-base font-semibold transition-colors hover:bg-white/8 sm:text-lg"
            >
              <Socket />
              {name}
            </button>
          </li>
        ))}
      </ul>
      <button type="button" disabled={busy} onClick={() => void make()} className="focus-ring mt-2 min-h-11 cursor-pointer rounded font-display font-semibold text-white/65 underline underline-offset-4 disabled:opacity-60">
        I need a key for another program
      </button>
      <Problem>{problem}</Problem>
      {opened && (
        <ConnectApp
          name={opened.name}
          app={ASSISTANTS[opened.name]}
          connected={!!apps.data?.some((a) => !opened.before.includes(a.id))}
          onClose={() => {
            setOpened(null);
            client.invalidateQueries({ queryKey: ["history", id] });
          }}
        />
      )}
      {fresh && <ShowKey made={fresh} onClose={() => setFresh(null)} />}
    </div>
  );
}

function Row({ name, about, label, onRemove }: { name: string; about: string; label: string; onRemove: () => void }) {
  return (
    <li className="flex items-center gap-4 rounded-2xl bg-white/8 py-2 pr-2 pl-5">
      <span className="min-w-0 flex-1">
        <span className="block truncate font-display text-xl font-semibold">{name}</span>
        <span className="text-white/65">{about}</span>
      </span>
      <button type="button" onClick={onRemove} aria-label={label} className="focus-ring min-h-11 cursor-pointer rounded-xl px-4 font-display font-semibold text-[#ff8f82] hover:bg-white/8">
        Remove
      </button>
    </li>
  );
}

/** An empty wall socket. Pointing at it lights the lamp. */
function Socket() {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" className="size-14 transition-transform group-active:scale-90">
      <rect x="2" y="2" width="60" height="60" rx="18" fill="#fff6dd" />
      <circle cx="32" cy="33" r="20" fill="#e9dcbd" />
      <path d="M25 27v9M39 27v9" stroke="#1d1a17" strokeWidth="5" strokeLinecap="round" />
      <path d="M29 45a3 3 0 0 1 6 0z" fill="#1d1a17" />
      <circle cx="53" cy="11" r="3.5" className="fill-[#cbbd9c] transition-colors group-hover:fill-[#e23b2e]" />
    </svg>
  );
}
