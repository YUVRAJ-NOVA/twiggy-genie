import { z } from "zod";
import { ask } from "@/account/api";
import { ALLERGENS, DIETS, dishSchema } from "@/kitchen/api";

const problemSchema = z.object({
  reason: z.enum(["allergen", "diet", "other_city", "closed"]),
  allergens: z.array(z.enum(ALLERGENS)),
  detail: z.string(),
});

const fromSchema = z.object({ id: z.string(), name: z.string(), city: z.string() });

const lineSchema = dishSchema.omit({ id: true, restaurant: true, rating: true }).extend({
  dish_id: z.string(),
  quantity: z.number(),
  added_by: z.string(),
  problems: z.array(problemSchema),
  instead: z.array(dishSchema),
});
export type Line = z.infer<typeof lineSchema>;

const cartSchema = z.object({
  version: z.number(),
  restaurant: fromSchema.nullable(),
  lines: z.array(lineSchema),
  count: z.number(),
  total: z.number(),
  minutes: z.number().nullable(),
  budget: z.number().nullable(),
  over_budget_by: z.number(),
  only_this_order: z.object({ diet: z.enum(DIETS).nullable(), avoid: z.array(z.enum(ALLERGENS)) }),
  can_order: z.boolean(),
  /** This cart changes an order that was already placed. */
  changing: z.object({ order_id: z.string(), restaurant: fromSchema, paid: z.number(), seconds_left: z.number() }).nullable(),
  more: z.array(dishSchema),
});
export type Cart = z.infer<typeof cartSchema>;

/** Why the server did not put a dish in the cart, and what it offers instead. */
export const refusalSchema = z.object({
  reason: z.enum([...problemSchema.shape.reason.options, "ask_allergies_first", "other_restaurant", "too_many", "changing_order"]),
  detail: z.string(),
  restaurant: fromSchema.nullable(),
  instead: z.array(dishSchema),
});
export type Refusal = z.infer<typeof refusalSchema>;

/** `leaving`: the restaurant whose dishes the person agreed to drop. */
export type PutOptions = { insteadOf?: string; leaving?: string };

export const getCart = () => ask("/api/cart", cartSchema);
export const emptyCart = () => ask("/api/cart", cartSchema, "DELETE");

/** Makes the cart hold exactly this many, so a request that is sent twice adds nothing twice. */
export const putDish = (id: string, quantity: number, { insteadOf, leaving }: PutOptions) =>
  ask(`/api/cart/dishes/${id}`, cartSchema, "PUT", { quantity, instead_of: insteadOf, leaving });
