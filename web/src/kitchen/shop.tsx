import type { ReactNode } from "react";
import type { RestaurantFacts } from "./api";

export function Star({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-[.2em]">
      <svg viewBox="0 0 24 24" aria-hidden="true" className="size-[.8em] shrink-0">
        <path d="M12 2l3 6.6 7 .8-5.2 4.9 1.4 7.1L12 17.9 5.8 21.4l1.4-7.1L2 9.4l7-.8Z" fill="var(--star, #e08a00)" stroke="var(--star, #e08a00)" strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
      {children}
    </span>
  );
}

export function Chilli({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-[.2em]">
      <svg viewBox="-11 -7 23 14" aria-hidden="true" className="h-[.75em] w-[1.2em] shrink-0">
        <path d="M-7 0C-3-5 5-4 10 1C4 1-2 5-7 0Z" fill="#d9261c" />
        <path d="M-7 0C-9-1-9-3-10-4" stroke="#12803c" strokeWidth="2.4" fill="none" strokeLinecap="round" />
      </svg>
      {children}
    </span>
  );
}

/** Of four, as in the data: 1 is simple, 4 is expensive. */
export function PriceBand({ of }: { of: number }) {
  return (
    <span role="img" aria-label={`Price level ${of} of 4`} className="tracking-tight">
      {"₹".repeat(of)}
      <span className="opacity-30">{"₹".repeat(4 - of)}</span>
    </span>
  );
}

/** "18:00-02:00" becomes "6 pm to 2 am". */
export function hours(open: string) {
  return open
    .split("-")
    .map((t) => {
      const [h, m] = t.split(":").map(Number);
      return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "am" : "pm"}`;
    })
    .join(" to ");
}

const CLOTH = ["#d9261c", "#0f6b32", "#e87708", "#7a2f8f", "#14607a", "#b8860b", "#c2356b", "#3f5fc4"];
/** The same kind of kitchen always gets the same colour, whatever the kitchens are. */
export const cloth = (cuisine: string) =>
  CLOTH[[...cuisine].reduce((sum, c) => (sum * 94 + c.charCodeAt(0)) % 9973, 0) % CLOTH.length];

export function Facts({ of: r }: { of: RestaurantFacts }) {
  return (
    <>
      <Star>{r.rating.toFixed(1)}</Star>
      <PriceBand of={r.price_band} />
      <span className="tabular-nums">{r.distance_km} km</span>
      <span>{hours(r.open_hours)}</span>
    </>
  );
}
