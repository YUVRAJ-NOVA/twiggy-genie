import { z } from "zod";
import { ask, Refused } from "@/account/api";
import { ALLERGENS, DIETS } from "@/kitchen/api";

const lineSchema = z.object({
  dish_id: z.string(),
  food: z.string(),
  name: z.string(),
  quantity: z.number(),
  price: z.number(),
});

const shared = {
  restaurant: z.object({ id: z.string(), name: z.string() }),
  lines: z.array(lineSchema),
  total: z.number(),
  minutes: z.number(),
  city: z.string(),
  address: z.string().nullable(),
};

const questionSchema = z.object({ reason: z.enum(["high_value", "over_budget"]), detail: z.string() });

const billSchema = z.object({
  ...shared,
  confirmation_id: z.string(),
  seconds_left: z.number(),
  budget: z.number().nullable(),
  ask_again: z.array(questionSchema),
  safety: z.object({ diet: z.enum(DIETS), avoid: z.array(z.enum(ALLERGENS)) }),
});
export type Bill = z.infer<typeof billSchema>;

const orderSchema = z.object({
  ...shared,
  id: z.string(),
  status: z.enum(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]),
  arrives_at: z.string(),
  placed_at: z.string(),
  placed_by: z.string(),
});
export type Order = z.infer<typeof orderSchema>;

const refusalSchema = z.object({ reason: z.string(), detail: z.string(), order: orderSchema.nullable() });
export type NoOrder = z.infer<typeof refusalSchema>;

export const getBill = () => ask("/api/cart/preview", billSchema, "POST", {});
export const getOrders = () => ask("/api/orders", z.array(orderSchema));

/** What the server said when it did not order, or nothing if it never answered. */
export const whyNot = (e: unknown) => (e instanceof Refused ? refusalSchema.safeParse(e.body).data : undefined);

/** If the answer gets lost, asks once more: the same confirmation id can never order twice. */
export async function placeOrder(bill: Bill, approved: boolean): Promise<Order> {
  const send = () =>
    ask("/api/orders", orderSchema, "POST", {
      confirmation_id: bill.confirmation_id,
      ...(approved && { approved_total: bill.total }),
    }).catch((e: unknown) => {
      const done = whyNot(e)?.order;
      if (done) return done;
      throw e;
    });
  try {
    return await send();
  } catch (e) {
    if (e instanceof Refused && e.status < 500) throw e;
    return send();
  }
}
