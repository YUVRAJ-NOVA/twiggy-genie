import type { ReactNode } from "react";
import type { Allergen, Diet } from "./api";

const ALLERGEN_ICON: Record<Allergen, ReactNode> = {
  peanut: (
    <g>
      <path d="M12 8C17 3 23 7 21 13C20 16 22 17 25 17C32 17 35 25 30 30C24 36 15 33 15 26C15 22 14 21 11 19C7 16 8 11 12 8Z" fill="#dba055" />
      <path d="M13 12L17 9M12 16L19 12M18 25L25 20M19 30L30 22" stroke="#a86a28" strokeWidth="1.8" strokeLinecap="round" />
    </g>
  ),
  tree_nut: (
    <g>
      <path d="M9 25C5 13 17 5 29 9C36 12 33 20 27 18C21 16 18 20 20 25C22 33 12 35 9 25Z" fill="#f0d397" />
      <path d="M13 24C11 16 18 11 26 12" stroke="#c79a51" strokeWidth="2" fill="none" strokeLinecap="round" />
    </g>
  ),
  dairy: (
    <g>
      <path d="M14 6H26V12L30 19V32C30 34 29 35 27 35H13C11 35 10 34 10 32V19L14 12Z" fill="#fff" stroke="#9db4c0" strokeWidth="1.8" />
      <path d="M11 22C16 18 23 26 29 21V32C29 33.4 28.4 34 27 34H13C11.6 34 11 33.4 11 32Z" fill="#bfe0f2" />
      <path d="M13 6H27" stroke="#3f7fa6" strokeWidth="3.4" strokeLinecap="round" />
    </g>
  ),
  gluten: (
    <g fill="#e0a52c">
      <path d="M20 36V10" stroke="#a97413" strokeWidth="2.2" strokeLinecap="round" />
      <path d="M20 12C16 9 17 5 20 3C23 5 24 9 20 12ZM19 20C13 20 11 16 11 12C16 12 19 15 19 20ZM21 20C27 20 29 16 29 12C24 12 21 15 21 20ZM19 28C13 28 11 24 11 20C16 20 19 23 19 28ZM21 28C27 28 29 24 29 20C24 20 21 23 21 28Z" />
    </g>
  ),
  egg: (
    <g>
      <path d="M20 5C27 5 32 16 32 23C32 31 27 35 20 35C13 35 8 31 8 23C8 16 13 5 20 5Z" fill="#fff6e4" stroke="#d8b98a" strokeWidth="1.8" />
      <circle cx="20" cy="24" r="6.4" fill="#ffb01f" />
    </g>
  ),
  soy: (
    <g>
      <path d="M6 28C8 14 22 5 34 9C34 23 22 34 9 33C7 32 6 30 6 28Z" fill="#77ab3c" />
      <circle cx="14" cy="26" r="4" fill="#c5e08a" />
      <circle cx="21" cy="20" r="4" fill="#c5e08a" />
      <circle cx="28" cy="14" r="3.4" fill="#c5e08a" />
    </g>
  ),
  shellfish: (
    <g>
      <path d="M12 30C3 21 9 7 22 7C30 7 35 13 33 21C31 20 29 20 27 21C28 16 23 13 19 16C15 19 17 25 20 28Z" fill="#ff7d50" />
      <path d="M10 22L17 21M13 13L18 17M22 8L21 15M31 13L25 16" stroke="#ffd0b5" strokeWidth="2" strokeLinecap="round" />
      <path d="M12 29L6 35L14 34L18 37L20 28Z" fill="#dc4a26" />
      <circle cx="29" cy="15" r="1.4" fill="#2a0f08" />
    </g>
  ),
};

export function AllergenIcon({ of }: { of: Allergen }) {
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true" className="size-full">
      {ALLERGEN_ICON[of]}
    </svg>
  );
}

/** The square marks printed on Indian food packets, plus a leaf for Jain. */
export function DietMark({ of }: { of: Diet }) {
  const colour = { veg: "#12803c", jain: "#12803c", eggetarian: "#c98a00", nonveg: "#a4341f" }[of];
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="size-full">
      <rect x="2" y="2" width="20" height="20" rx="4" fill="#fff" stroke={colour} strokeWidth="2.6" />
      {of === "nonveg" && <path d="M12 6.5L18 17H6Z" fill={colour} />}
      {of === "jain" && <path d="M7 17C5 9 11 6 18 6C18 13 15 18 9 17M7 19L13 11" fill={colour} stroke={colour} strokeWidth="1.4" />}
      {(of === "veg" || of === "eggetarian") && <circle cx="12" cy="12" r="5.2" fill={colour} />}
    </svg>
  );
}

export function Lamp() {
  return (
    <svg viewBox="0 0 100 100" aria-hidden="true" className="size-full overflow-visible">
      <path d="M50 20C42 12 58 8 50 0" stroke="#fff3d1" strokeWidth="4" fill="none" strokeLinecap="round" className="smoke" />
      <path d="M46 26H56L58 33H44Z" fill="#7a4a05" />
      <circle cx="51" cy="24" r="4.5" fill="#7a4a05" />
      <path d="M26 46C22 38 10 38 11 49C12 58 22 60 30 60" stroke="#7a4a05" strokeWidth="6" fill="none" strokeLinecap="round" />
      <path d="M26 44C34 34 66 34 74 42C80 42 86 38 94 34C92 48 84 60 68 64C58 70 44 70 36 64C28 60 23 52 26 44Z" fill="#7a4a05" />
      <path d="M34 47C40 40 54 39 62 42" stroke="#ffd766" strokeWidth="4" fill="none" strokeLinecap="round" />
      <path d="M44 67H58L64 78H38Z" fill="#7a4a05" />
      <path d="M32 80H70" stroke="#7a4a05" strokeWidth="6" strokeLinecap="round" />
    </svg>
  );
}

export function Lid() {
  return (
    <svg viewBox="0 0 100 100" aria-hidden="true" className="size-full overflow-visible">
      <circle cx="50" cy="50" r="49.4" fill="#b7c2c6" />
      <circle cx="50" cy="50" r="46" fill="#dbe2e4" />
      <path d="M50 50L8 32A46 46 0 0 1 34 7Z" fill="#fff" />
      <path d="M50 50L92 68A46 46 0 0 1 66 93Z" fill="#c2ccd0" />
      <path d="M50 50L94 40A46 46 0 0 1 95 55Z" fill="#f3f6f7" />
      <circle cx="50" cy="50" r="30" fill="none" stroke="#a7b3b8" strokeWidth="1.4" />
      <circle cx="52" cy="53.5" r="12" fill="#8c999e" />
      <circle cx="50" cy="50" r="12" fill="#eef2f3" />
      <path d="M43 47A8 8 0 0 1 51 42" stroke="#fff" strokeWidth="3.4" fill="none" strokeLinecap="round" />
    </svg>
  );
}
