/** Draw it inside an svg with viewBox="0 0 90 70". */
export function Scooter({ line = "#1d1410" }: { line?: string }) {
  return (
    <>
        <g fill="none" stroke={line} strokeWidth="6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M20 54H46L58 34H68L74 54" stroke="#d9261c" strokeWidth="9" />
          <path d="M66 34L62 18H70" />
        </g>
        <rect x="8" y="22" width="28" height="24" rx="4" fill="#fffdf8" stroke={line} strokeWidth="4" />
        <circle cx="20" cy="58" r="9" fill="#fffdf8" stroke={line} strokeWidth="5" />
        <circle cx="74" cy="58" r="9" fill="#fffdf8" stroke={line} strokeWidth="5" />
    </>
  );
}
