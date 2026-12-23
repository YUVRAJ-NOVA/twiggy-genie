/** Small drawing helpers. Same seed, same picture, on the server and in the browser. */

export type Rand = () => number;

export function seeded(text: string): Rand {
  let h = 2166136261;
  for (const c of text) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  };
}

export const r1 = (n: number) => Math.round(n * 10) / 10;

export type Spot = { x: number; y: number; a: number };

/** Points spread evenly over a round bowl, never on top of each other. */
export function scatter(rand: Rand, count: number, radius: number, gap: number): Spot[] {
  const spots: Spot[] = [];
  for (let tries = 0; spots.length < count && tries < count * 60; tries++) {
    const angle = rand() * Math.PI * 2;
    const reach = Math.sqrt(rand()) * radius;
    const spot = {
      x: r1(50 + Math.cos(angle) * reach),
      y: r1(50 + Math.sin(angle) * reach),
      a: Math.round(rand() * 360),
    };
    if (spots.every((s) => (s.x - spot.x) ** 2 + (s.y - spot.y) ** 2 > gap * gap)) spots.push(spot);
  }
  return spots;
}

/** Many short strokes in one path: rice grains, sprouts, shredded cabbage. */
export function grains(rand: Rand, count: number, radius: number, length: number): string {
  let d = "";
  for (let i = 0; i < count; i++) {
    const angle = rand() * Math.PI * 2;
    const reach = Math.sqrt(rand()) * radius;
    const turn = rand() * Math.PI;
    const x = 50 + Math.cos(angle) * reach;
    const y = 50 + Math.sin(angle) * reach;
    d += `M${r1(x)} ${r1(y)}l${r1(Math.cos(turn) * length)} ${r1(Math.sin(turn) * length)}`;
  }
  return d;
}

/** Loose loops for noodles. */
export function loops(rand: Rand, count: number, radius: number): string {
  let d = "";
  for (let i = 0; i < count; i++) {
    const a = rand() * Math.PI * 2;
    const b = a + 1.4 + rand() * 2.4;
    const p = (t: number, k: number) =>
      `${r1(50 + Math.cos(t) * radius * k)} ${r1(50 + Math.sin(t) * radius * k)}`;
    d += `M${p(a, 0.98)}C${p(a + 1, 0.3 + rand())} ${p(b - 1, 0.3 + rand())} ${p(b, 0.98)}`;
  }
  return d;
}
