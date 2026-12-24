"use client";

import { useState, type ReactNode } from "react";
import { Refused } from "./api";
import { BigButton, Problem, Sheet } from "./sheet";

type CardProps = {
  title: string;
  picture: ReactNode;
  children: ReactNode;
  yes: string;
  no: string;
  careful?: boolean;
  onYes: () => Promise<void>;
  onClose: () => void;
};

/** "No" has the focus, so pressing Enter by habit changes nothing. */
export function Card({ title, picture, children, yes, no, careful, onYes, onClose }: CardProps) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  return (
    <Sheet label={title} onClose={onClose}>
      <div aria-hidden="true" className="-mx-6 -mt-7 mb-5 overflow-hidden rounded-t-[1.25rem] bg-[#ffc72c]">
        {picture}
      </div>
      <h2 className="font-modak text-4xl leading-[1.05] text-balance">{title}</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setProblem("");
          try {
            await onYes();
            onClose();
          } catch (e) {
            setProblem(e instanceof Refused ? e.message : "That did not work. Nothing was changed.");
            setBusy(false);
          }
        }}
      >
        <div className="mt-2 space-y-3 text-lg leading-snug">{children}</div>
        <div className="mt-5 space-y-2">
          <Problem>{problem}</Problem>
          <BigButton type="submit" busy={busy} style={careful ? { background: "#b3231a" } : undefined}>
            {busy ? "One moment…" : yes}
          </BigButton>
          <button
            type="button"
            data-focus
            onClick={onClose}
            className="focus-ring min-h-13 w-full cursor-pointer rounded-full border-2 border-coal px-6 font-display text-lg font-semibold"
          >
            {no}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
