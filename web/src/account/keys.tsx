"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { auth } from "@/auth/client";
import { getKeys, makeKey, Refused, type Key, type NewKey } from "./api";
import { useQuestion } from "./choices";
import { Part } from "./part";
import { BigButton, Problem, Sheet } from "./sheet";

const ASSISTANTS = ["Claude", "ChatGPT", "Cursor", "Gemini", "Other"];
const DAYS = 90;

const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** Each AI assistant gets its own key, so one can be removed without breaking the others. */
export function Keys() {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const keys = useQuery({ queryKey: ["keys", id], enabled: !!id, queryFn: getKeys });
  const ask = useQuestion((s) => s.ask);
  const [fresh, setFresh] = useState<NewKey | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function attempt(action: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    try {
      await action();
    } catch (e) {
      setProblem(e instanceof Refused ? e.message : "That did not work. Try again.");
    }
    setBusy(false);
    client.invalidateQueries({ queryKey: ["keys", id] });
    client.invalidateQueries({ queryKey: ["history", id] });
  }

  async function make(name: string) {
    const { token, ...info } = await makeKey(name, DAYS);
    client.setQueryData<Key[]>(["keys", id], (now) => [info, ...(now ?? [])]);
    setFresh({ token, ...info });
  }

  return (
    <Part title="Let my AI assistant order">
      <ul className="space-y-2">
        {keys.data?.map((k) => (
          <li key={k.id} className="flex items-center gap-4 rounded-2xl bg-white/8 py-2 pr-2 pl-5">
            <span className="min-w-0 flex-1">
              <span className="block truncate font-display text-xl font-semibold">{k.name}</span>
              <span className="text-white/65">
                ends in {k.ending} · {k.last_used_at ? `used ${day(k.last_used_at)}` : "not used yet"}
                {k.expires_at && ` · works until ${day(k.expires_at)}`}
              </span>
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={() => ask({ about: "key", key: k })}
              aria-label={`Remove the ${k.name} key that ends in ${k.ending}`}
              className="focus-ring min-h-11 cursor-pointer rounded-xl px-4 font-display font-semibold text-[#ff8f82] hover:bg-white/8"
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      {keys.isError && !keys.data && (
        <button type="button" onClick={() => keys.refetch()} className="focus-ring min-h-11 cursor-pointer rounded font-display font-semibold underline underline-offset-4">
          Could not load your keys. Try again
        </button>
      )}
      <p className="mt-5 font-display text-lg font-medium text-white/65">New key for</p>
      <div className="mt-2 flex flex-wrap gap-2 font-display font-semibold">
        {ASSISTANTS.map((name) => (
          <button
            key={name}
            type="button"
            disabled={busy}
            onClick={() => attempt(() => make(name))}
            className="focus-ring min-h-11 cursor-pointer rounded-full border-2 border-white/30 px-5 transition-colors hover:border-[#ffc72c] hover:text-[#ffc72c] disabled:opacity-60"
          >
            {name}
          </button>
        ))}
      </div>
      <div className="mt-4">
        <Problem>{problem}</Problem>
      </div>
      {fresh && <Fresh made={fresh} onClose={() => setFresh(null)} />}
    </Part>
  );
}

function Fresh({ made, onClose }: { made: NewKey; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <Sheet label={`New key for ${made.name}`} onClose={onClose}>
      <h2 className="pr-10 font-modak text-4xl leading-none">Copy it now</h2>
      <p className="mt-3">You can see this key only once. Anyone who has it can order as you.</p>
      <code className="mt-4 block rounded-2xl bg-[#f1ece2] p-4 font-mono text-base break-all select-all">{made.token}</code>
      <div className="mt-4">
        <BigButton
          onClick={async () => {
            await navigator.clipboard.writeText(made.token);
            setCopied(true);
          }}
        >
          {copied ? "Copied ✓" : `Copy the ${made.name} key`}
        </BigButton>
      </div>
    </Sheet>
  );
}
