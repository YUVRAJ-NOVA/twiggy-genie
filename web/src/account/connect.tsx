"use client";

import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useState } from "react";
import { auth } from "@/auth/client";
import { getKeys, type NewKey } from "./api";
import { ASSISTANTS } from "./assistants";
import { BigButton, Sheet } from "./sheet";

/** Shows a new key once, ready to use, and notices by itself when the assistant arrives. */
export function Connect({ made, onClose }: { made: NewKey; onClose: () => void }) {
  const id = auth.useSession().data?.user.id;
  const [copied, setCopied] = useState(false);
  const [shown, setShown] = useState(false);
  const { data: connected = false } = useQuery({
    queryKey: ["keys", id],
    queryFn: getKeys,
    select: (keys) => !!keys.find((k) => k.id === made.id)?.last_used_at,
  });
  const { link, paste, where } = (ASSISTANTS[made.name] ?? ASSISTANTS.Other)(`${window.location.origin}/mcp`, made.token);

  async function copy() {
    await navigator.clipboard.writeText(paste);
    setCopied(true);
  }

  return (
    <Sheet label={`Connect ${made.name}`} onClose={onClose}>
      <Cable connected={connected} />
      <div aria-live="polite">
        <h2 className="mt-3 font-modak text-4xl leading-none">{connected ? `${made.name} is in!` : `Connect ${made.name}`}</h2>
      </div>
      {connected ? (
        <>
          <p className="mt-3 text-lg">Try: “Order me something nice from Twiggy.”</p>
          <div className="mt-5">
            <BigButton onClick={onClose}>Done</BigButton>
          </div>
        </>
      ) : (
        <>
          {link && (
            <a
              href={link}
              className="focus-ring mt-5 grid min-h-13 place-items-center rounded-full bg-coal px-6 font-display text-lg font-semibold text-white transition-transform active:scale-[.97]"
            >
              Add to {made.name}
            </a>
          )}
          <p className="mt-4">{where}</p>
          <pre tabIndex={0} aria-label="Setup for your assistant" className="focus-ring no-scrollbar mt-3 max-h-40 overflow-auto rounded-2xl bg-[#f1ece2] p-4 font-mono text-sm break-all whitespace-pre-wrap">
            {shown ? paste : paste.replaceAll(made.token, `${made.token.slice(0, 4)}••••••••`)}
          </pre>
          <button type="button" aria-pressed={shown} onClick={() => setShown(!shown)} className="focus-ring mt-1 min-h-11 cursor-pointer rounded-xl px-2 font-display font-semibold underline underline-offset-4">
            {shown ? "Hide my key" : "Show my key"}
          </button>
          <button
            type="button"
            onClick={copy}
            className={`focus-ring mt-3 min-h-13 w-full cursor-pointer rounded-full px-6 font-display text-lg font-semibold transition-transform active:scale-[.97] ${link ? "border-2 border-coal" : "bg-coal text-white"}`}
          >
            {copied ? "Copied ✓" : "Copy"}
          </button>
          <p className="mt-4 text-coal/75">Shown only once. Anyone who has it can order as you.</p>
        </>
      )}
    </Sheet>
  );
}

/** A plug that waits in front of its socket, and goes in when the first call arrives. */
function Cable({ connected }: { connected: boolean }) {
  return (
    <svg viewBox="0 -16 320 118" aria-hidden className="overflow-visible mt-4 w-full max-w-80">
      <motion.g initial={false} animate={{ x: connected ? 44 : [0, 10, 0] }} transition={connected ? { type: "spring", stiffness: 320, damping: 16 } : { duration: 1.8, repeat: Infinity, ease: "easeInOut" }}>
        <path d="M-220 62H-10C40 62 40 45 92 45" fill="none" stroke="#1d1a17" strokeWidth="9" strokeLinecap="round" />
        <path d="M152 33h26M152 57h26" stroke="#8d857a" strokeWidth="7" strokeLinecap="round" />
        <rect x="92" y="18" width="62" height="54" rx="16" fill="#e23b2e" />
        <path d="M108 32v26M120 32v26" stroke="#fff" strokeOpacity=".55" strokeWidth="5" strokeLinecap="round" />
      </motion.g>
      <g>
        <path d="M262 45h300" stroke="#1d1a17" strokeWidth="9" />
        <rect x="198" y="12" width="68" height="66" rx="20" fill="#1d1a17" />
        <circle cx="246" cy="45" r="7" fill={connected ? "#ffc72c" : "#5d564d"} />
        <path d="M198 33h12M198 57h12" stroke="#000" strokeWidth="9" strokeLinecap="round" />
      </g>
      {connected && (
        <motion.path
          d="M196 4l-8-14M214 0v-14M180 14l-14-8M196 86l-8 14M180 76l-14 8"
          stroke="#ffc72c"
          strokeWidth="6"
          strokeLinecap="round"
          initial={{ pathLength: 0, opacity: 1 }}
          animate={{ pathLength: 1, opacity: 0 }}
          transition={{ duration: 0.8, delay: 0.15 }}
        />
      )}
    </svg>
  );
}
