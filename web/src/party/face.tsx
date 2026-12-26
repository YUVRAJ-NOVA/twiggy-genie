const COLOURS = ["#e4572e", "#12803c", "#2f6fdb", "#a83fa0", "#c98a00", "#0f8b8d", "#d6336c", "#6d4bc3"];

/** The same person always gets the same colour. */
export const colourOf = (id: string | null) => (id ? COLOURS[[...id].reduce((sum, c) => sum + c.charCodeAt(0), 0) % COLOURS.length] : "#1d1410");

export function Face({ name, id, small, done }: { name: string; id: string | null; small?: boolean; done?: boolean }) {
  return (
    <span aria-hidden="true" className="relative inline-block shrink-0">
      <span className={`grid place-items-center rounded-full border-2 border-white leading-none text-white ${small ? "size-6 font-display text-sm font-bold" : "size-12 pt-0.5 font-modak text-2xl"}`} style={{ backgroundColor: colourOf(id) }}>
        {[...name][0]?.toUpperCase()}
      </span>
      {done && (
        <svg viewBox="0 0 20 20" className="absolute -right-1 -bottom-1 size-5.5">
          <circle cx="10" cy="10" r="9" fill="#12803c" stroke="#fff" strokeWidth="2" />
          <path d="M6 10.5L9 13.5L14.5 7" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
    </span>
  );
}
