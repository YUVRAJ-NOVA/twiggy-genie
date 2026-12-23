import type { ReactNode } from "react";
import { type Rand, scatter } from "./draw";

/** Every topping is drawn around 0,0 so it can be dropped anywhere on a dish. */
const T = {
  leaf: (
    <g>
      <path d="M0 5C-1 1-6 1-5-3C-3-6-1-4 0-2C1-4 3-6 5-3C6 1 1 1 0 5Z" fill="#2f7d32" />
      <path d="M0 4V-2" stroke="#7cb342" strokeWidth=".9" strokeLinecap="round" />
    </g>
  ),
  chilli: (
    <g>
      <circle r="3.6" fill="#d7261e" />
      <circle r="2" fill="#ffb199" />
      <circle r=".7" fill="#d7261e" />
    </g>
  ),
  greenChilli: (
    <path d="M-7 1C-3-3 4-3 8 0C3 0-2 4-7 1Z" fill="#4c9a2a" />
  ),
  dryChilli: (
    <g>
      <path d="M-8 2C-4-4 4-4 9 1C3 0-2 6-8 2Z" fill="#8e1b12" />
      <path d="M-6 1C-2-2 2-2 6 0" stroke="#d3543f" strokeWidth=".9" fill="none" />
    </g>
  ),
  onion: (
    <g fill="none" stroke="#c65b8a">
      <circle r="5.5" strokeWidth="1.5" />
      <circle r="3" stroke="#f3cadb" strokeWidth="1.2" />
    </g>
  ),
  springOnion: (
    <g fill="none" strokeWidth="1.3">
      <circle r="2.4" stroke="#6cab2f" />
      <circle r=".9" stroke="#d7ecb0" />
    </g>
  ),
  cashew: <path d="M-5 2C-6-4 3-6 5 0C2-2-1-1-1 3C-2 5-5 5-5 2Z" fill="#f7e3b4" stroke="#d9b779" strokeWidth=".7" />,
  peanut: (
    <g>
      <ellipse rx="3.6" ry="2.6" fill="#d99a4e" />
      <path d="M-3 0H3" stroke="#a86a28" strokeWidth=".7" />
    </g>
  ),
  pistachio: <path d="M-3 0L0-2L3 0L0 2Z" fill="#8bab3e" />,
  saffron: <path d="M-4 1C-1-2 1 2 4-1" stroke="#d9480f" strokeWidth="1" fill="none" strokeLinecap="round" />,
  pomegranate: <circle r="2.1" fill="#c2185b" />,
  corn: <circle r="2" fill="#ffd54f" />,
  chickpea: (
    <g>
      <circle r="4.3" fill="#c98f42" />
      <path d="M-2-2.4C0-3.6 2-3 3-1.4" stroke="#f0c682" strokeWidth="1.1" fill="none" strokeLinecap="round" />
    </g>
  ),
  peas: <circle r="2.5" fill="#6fb52c" />,
  carrot: <rect x="-3.6" y="-1.3" width="7.2" height="2.6" rx="1" fill="#f57c1f" />,
  capsicum: <path d="M-7 3C-6-5 6-5 7 3L4 3C3-1-3-1-4 3Z" fill="#3f8f2e" />,
  redCapsicum: <path d="M-7 3C-6-5 6-5 7 3L4 3C3-1-3-1-4 3Z" fill="#d3362b" />,
  tomato: (
    <g>
      <circle r="5.4" fill="#e0402f" />
      <path d="M0-3.4V3.4M-3 1.7L3-1.7M-3-1.7L3 1.7" stroke="#ff9d86" strokeWidth="1.4" />
    </g>
  ),
  cucumber: (
    <g>
      <circle r="5.8" fill="#5a9c3a" />
      <circle r="4.6" fill="#dcefb9" />
      <circle r="1.9" fill="#bfe08c" />
    </g>
  ),
  lemon: (
    <g>
      <path d="M-9 0A9 9 0 0 1 9 0Z" fill="#f4c21b" />
      <path d="M-7.2-.6A7.2 7.2 0 0 1 7.2-.6Z" fill="#fff0a0" />
      <path d="M0-.6V-7M0-.6L-4.6-5.2M0-.6L4.6-5.2" stroke="#f4c21b" strokeWidth=".9" />
    </g>
  ),
  mustard: <circle r="1.1" fill="#3b241a" />,
  curryLeaf: <path d="M-7 0C-3-4 3-4 7 0C3 4-3 4-7 0Z" fill="#336b25" />,
  sev: <path d="M-5 0C-2-3 2 3 5 0" stroke="#f3b32b" strokeWidth="1.3" fill="none" strokeLinecap="round" />,
  butter: (
    <g>
      <rect x="-5" y="-4" width="11" height="9" rx="1.6" fill="#d9a520" opacity=".5" />
      <rect x="-6" y="-5" width="11" height="9" rx="1.6" fill="#fff1a8" />
    </g>
  ),
  egg: (
    <g>
      <ellipse cx="1.4" cy="2" rx="9.4" ry="7.6" fill="#7a3b12" opacity=".35" />
      <ellipse rx="9.4" ry="7.6" fill="#fffaf0" />
      <circle cx=".5" r="4.3" fill="#ffb01f" />
      <path d="M-2-1.6C-1-3 1-3 2-2" stroke="#ffe08a" strokeWidth="1.1" fill="none" strokeLinecap="round" />
    </g>
  ),
  paneer: (
    <g>
      <rect x="-5.4" y="-4.4" width="13" height="12" rx="2.4" fill="#5e2508" opacity=".35" />
      <rect x="-7" y="-6.4" width="13" height="12" rx="2.4" fill="#fff4dc" />
      <path d="M-7 3H6V3.4C6 5-1 6-5 5.6C-6.4 5.4-7 4.6-7 3Z" fill="#ecd2a3" />
    </g>
  ),
  tikka: (
    <g>
      <rect x="-5.4" y="-4.4" width="13" height="12" rx="2.4" fill="#5e2508" opacity=".35" />
      <rect x="-7" y="-6.4" width="13" height="12" rx="2.4" fill="#f59b3c" />
      <path d="M-6-3L4-5M-6.4 1L5.4-1.6M-5 5L5.4 2.4" stroke="#7b2f0e" strokeWidth="1.7" strokeLinecap="round" />
    </g>
  ),
  chicken: (
    <g>
      <path d="M-8 4C-10-5 0-9 7-5C12-1 9 8 2 8C-2 9-7 9-8 4Z" fill="#4c1a08" opacity=".35" />
      <path d="M-9 2C-11-7-1-11 6-7C11-3 8 6 1 6C-3 7-8 7-9 2Z" fill="#c9702c" />
      <path d="M-5-2C-3-6 2-7 5-5" stroke="#f3b475" strokeWidth="2" fill="none" strokeLinecap="round" />
    </g>
  ),
  grilled: (
    <g>
      <path d="M-13 3C-14-6 0-9 12-6C17-3 14 6 6 7C-2 9-12 9-13 3Z" fill="#c67a3a" />
      <path d="M-8-4L-3 7M-2-6L3 7M4-7L9 5" stroke="#5b2a10" strokeWidth="2" strokeLinecap="round" />
    </g>
  ),
  mutton: (
    <g>
      <path d="M-8 4C-10-5 0-9 7-5C12-1 9 8 2 8C-2 9-7 9-8 4Z" fill="#250903" opacity=".4" />
      <path d="M-9 2C-11-7-1-11 6-7C11-3 8 6 1 6C-3 7-8 7-9 2Z" fill="#7b3413" />
      <circle cx="1" cy="-1" r="3" fill="#f3e2c4" />
      <circle cx="1" cy="-1" r="1.3" fill="#a5562c" />
    </g>
  ),
  prawn: (
    <g>
      <path d="M-6 6C-12-4-2-12 7-7C11-4 11 3 6 6C8 0 4-3 0-2C-4 0-3 4-1 7C-3 9-5 8-6 6Z" fill="#ff8a5c" />
      <path d="M-7-1L-2-1M-4-7L-1-3M3-8L2-3M9-4L5-1" stroke="#ffd0b5" strokeWidth="1.5" strokeLinecap="round" />
      <path d="M-1 7L-4 12L1 10L4 12L2 7Z" fill="#e2512b" />
    </g>
  ),
  ball: (
    <g>
      <circle cx="1.4" cy="2" r="7.4" fill="#2b0d04" opacity=".35" />
      <circle r="7.4" fill="#8c3d14" />
      <path d="M-4-2.6C-2.6-5 0-5.6 2-5" stroke="#e79a55" strokeWidth="1.8" fill="none" strokeLinecap="round" />
    </g>
  ),
} satisfies Record<string, ReactNode>;

export type Topping = keyof typeof T;

export function Sprinkle({
  rand,
  of,
  count,
  radius = 32,
  gap = 9,
  scale = 1,
}: {
  rand: Rand;
  of: Topping;
  count: number;
  radius?: number;
  gap?: number;
  scale?: number;
}) {
  return scatter(rand, count, radius, gap).map((s, i) => (
    <g key={i} transform={`translate(${s.x} ${s.y}) rotate(${s.a}) scale(${scale})`}>
      {T[of]}
    </g>
  ));
}

export function Place({ of, x, y, a = 0, scale = 1 }: { of: Topping; x: number; y: number; a?: number; scale?: number }) {
  return <g transform={`translate(${x} ${y}) rotate(${a}) scale(${scale})`}>{T[of]}</g>;
}
