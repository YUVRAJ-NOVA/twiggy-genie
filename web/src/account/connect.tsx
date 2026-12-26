"use client";

import { useState } from "react";
import type { NewKey } from "./api";
import type { Assistant } from "./assistants";
import { Cable } from "./cable";
import { BigButton, Problem, Sheet } from "./sheet";

const step = "grid size-9 shrink-0 place-items-center rounded-full bg-[#ffc72c] font-display text-lg font-bold";
const outline = "focus-ring grid min-h-13 w-full cursor-pointer place-items-center rounded-full border-2 border-coal px-6 font-display text-lg font-semibold transition-transform active:scale-[.97]";

function useCopy() {
  const [copied, setCopied] = useState(false);
  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
  };
  return { copied, copy };
}

/** Copy one link, open the app, press Allow. The plug goes in by itself when the app arrives. */
export function ConnectApp({ name, app, connected, onClose }: { name: string; app: Assistant; connected: boolean; onClose: () => void }) {
  const { copied, copy } = useCopy();
  const { origin, protocol } = window.location;
  return (
    <Sheet label={`Connect ${name}`} onClose={onClose}>
      <Cable connected={connected} />
      <div aria-live="polite">
        <h2 className="mt-3 font-modak text-4xl leading-none">{connected ? `${name} is in!` : `Connect ${name}`}</h2>
      </div>
      {connected ? (
        <>
          <p className="mt-3 text-lg">
            Now ask {name}: <b className="font-semibold">“Order something spicy under ₹300 from Twiggy.”</b>
          </p>
          <div className="mt-5">
            <BigButton onClick={onClose}>Done</BigButton>
          </div>
        </>
      ) : (
        <>
          {app.note && <p className="mt-2 text-lg leading-snug">{app.note}</p>}
          {protocol !== "https:" && (
            <div className="mt-4">
              <Problem>{name} cannot reach a website that runs only on your computer. Use the live one.</Problem>
            </div>
          )}
          <ol className="mt-5 space-y-4">
            <li className="flex items-center gap-3">
              <span className={step}>1</span>
              <BigButton onClick={() => void copy(`${origin}/mcp`)}>{copied ? "Copied ✓" : "Copy Twiggy’s link"}</BigButton>
            </li>
            <li className="flex items-center gap-3">
              <span className={step}>2</span>
              <a href={app.open} target="_blank" rel="noreferrer" className={outline}>
                Open {name}
              </a>
            </li>
            <li className="flex gap-3">
              <span className={step}>3</span>
              <ul className="flex min-w-0 flex-1 flex-col gap-1.5 font-display text-lg leading-tight font-semibold">
                {app.steps.map((s) => (
                  <li key={s} className="rounded-xl bg-[#f1ece2] px-4 py-2.5">
                    {s}
                  </li>
                ))}
              </ul>
            </li>
            <li className="flex items-center gap-3 font-display text-lg font-semibold">
              <span className={step}>4</span> Sign in here and press Allow
            </li>
          </ol>
        </>
      )}
    </Sheet>
  );
}

/** For testers and other programs: a key, shown once. */
export function ShowKey({ made, onClose }: { made: NewKey; onClose: () => void }) {
  const { copied, copy } = useCopy();
  const [shown, setShown] = useState(false);
  const paste = `${window.location.origin}/mcp\nAuthorization: Bearer ${made.token}`;
  return (
    <Sheet label="Your key" onClose={onClose}>
      <h2 className="pr-10 font-modak text-4xl leading-none">Your key</h2>
      <p className="mt-3">Any program that speaks MCP needs this address and this header.</p>
      <pre tabIndex={0} aria-label="Address and key" className="focus-ring no-scrollbar mt-3 max-h-40 overflow-auto rounded-2xl bg-[#f1ece2] p-4 font-mono text-sm break-all whitespace-pre-wrap">
        {shown ? paste : paste.replace(made.token, `${made.token.slice(0, 4)}••••••••`)}
      </pre>
      <button type="button" aria-pressed={shown} onClick={() => setShown(!shown)} className="focus-ring mt-1 min-h-11 cursor-pointer rounded-xl px-2 font-display font-semibold underline underline-offset-4">
        {shown ? "Hide my key" : "Show my key"}
      </button>
      <div className="mt-3">
        <BigButton onClick={() => void copy(paste)}>{copied ? "Copied ✓" : "Copy"}</BigButton>
      </div>
      <p className="mt-4 text-coal/75">Shown only once. Anyone who has it can order as you.</p>
    </Sheet>
  );
}
