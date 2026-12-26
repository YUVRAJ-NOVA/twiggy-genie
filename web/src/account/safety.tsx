"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { auth } from "@/auth/client";
import { ALLERGEN_LABEL, DIET_LABEL, type Allergen, type Diet } from "@/kitchen/api";
import { getHistory, type Event } from "./api";
import { Part } from "./part";
import { BigButton, Field, Problem, Sheet } from "./sheet";
import { explain, SHORTEST_PASSWORD } from "./sign-in";

const when = (at: string) =>
  new Date(at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

const SAY: Record<string, (what: string) => string> = {
  allergen_added: (w) => `Keep away ${ALLERGEN_LABEL[w as Allergen]?.toLowerCase() ?? w}`,
  allergen_allowed: (w) => `${ALLERGEN_LABEL[w as Allergen] ?? w} allowed again`,
  diet: (w) => `Diet: ${DIET_LABEL[w as Diet] ?? w}`,
  city: (w) => `Moved to ${w}`,
  key_made: (w) => `New key for ${w}`,
  key_removed: (w) => `${w} key removed`,
  key_first_used: (w) => `${w} came in for the first time`,
  app_first_used: (w) => `${w} came in for the first time`,
  app_removed: (w) => `${w} disconnected`,
};
const FEW = 4;

/** So a person can notice when someone else, or an assistant, did something. */
export function History() {
  const { data } = useHistory();
  if (!data?.length) return null;
  return (
    <Part title="What changed">
      <ChangeList />
    </Part>
  );
}

function useHistory() {
  const id = auth.useSession().data?.user.id;
  return useQuery({ queryKey: ["history", id], enabled: !!id, queryFn: getHistory });
}

export function ChangeList() {
  const { data = [] } = useHistory();
  const [all, setAll] = useState(false);
  return (
    <>
      <ul className="divide-y divide-white/12">
        {(all ? data : data.slice(0, FEW)).map((e: Event) => (
          <li key={e.at + e.kind + e.what} className="flex items-baseline justify-between gap-4 py-2.5">
            <span className={`font-display text-lg font-semibold ${e.kind === "allergen_allowed" ? "text-[#ff8f82]" : ""}`}>
              {SAY[e.kind]?.(e.what) ?? e.what}
            </span>
            <span className="shrink-0 text-white/65">
              {e.by === "website" ? "" : `${e.by} · `}
              {when(e.at)}
            </span>
          </li>
        ))}
      </ul>
      {data.length > FEW && !all && (
        <button type="button" onClick={() => setAll(true)} className="focus-ring mt-2 min-h-11 cursor-pointer rounded font-display font-semibold underline underline-offset-4">
          Show all
        </button>
      )}
    </>
  );
}

export function NewPassword({ onClose }: { onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  return (
    <Sheet label="Change password" onClose={onClose}>
      <h2 className="pr-10 font-modak text-4xl leading-none">New password</h2>
      <form
        className="mt-5 space-y-3.5"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          setBusy(true);
          setProblem("");
          const { error } = await auth.changePassword({
            currentPassword: String(form.get("old")),
            newPassword: String(form.get("new")),
            // Whoever knew the old password must not stay signed in.
            revokeOtherSessions: true,
          });
          setBusy(false);
          if (error) return setProblem(explain(error));
          onClose();
        }}
      >
        <Field label="Password now" name="old" type="password" autoComplete="current-password" />
        <Field label="New password" name="new" type="password" autoComplete="new-password" minLength={SHORTEST_PASSWORD} maxLength={128} placeholder={`${SHORTEST_PASSWORD} or more letters`} />
        <Problem>{problem}</Problem>
        <BigButton type="submit" busy={busy}>
          {busy ? "One moment…" : "Change it"}
        </BigButton>
        <p className="text-center text-coal/70">Other devices are signed out.</p>
      </form>
    </Sheet>
  );
}
