export type Bowl<Dish> = Dish | null | undefined;

/**
 * Dishes that stay keep their own bowl, and new ones fill the gaps.
 *
 * `before` must be what lies on the plate now, not what lay there when the question was asked. Two
 * answers can overlap, for example while a profile loads, and the second one once emptied it.
 */
export function fillBowls<Dish extends { id: string }>(before: Bowl<Dish>[], answer: Dish[]): (Dish | null)[] {
  const stay = before.map((old) => (old && answer.find((d) => d.id === old.id)) || null);
  const fresh = answer.filter((d) => !stay.some((s) => s?.id === d.id));
  return stay.map((dish) => dish ?? fresh.shift() ?? null);
}
