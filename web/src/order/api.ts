import { z } from "zod";
import { ask, Refused } from "@/account/api";
import { eaterSchema } from "@/cart/api";
import { ALLERGENS, DIETS } from "@/kitchen/api";

const lineSchema = z.object({
  dish_id: z.string(),
  eater: eaterSchema.nullable(),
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
  change: z.object({ order_id: z.string(), paid: z.number(), difference: z.number() }).nullable(),
});
export type Bill = z.infer<typeof billSchema>;

const STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"] as const;
export type Status = (typeof STATUSES)[number];

const orderSchema = z.object({
  ...shared,
  id: z.string(),
  status: z.enum(STATUSES),
  placed_at: z.string(),
  placed_by: z.string(),
  on_hold: z.boolean(),
  times: z.object({ ACCEPTED: z.string(), PREPARING: z.string(), OUT_FOR_DELIVERY: z.string(), DELIVERED: z.string() }),
  now: z.string(),
  seconds_per_minute: z.number(),
  payments: z.array(z.object({ amount: z.number(), reason: z.enum(["order", "change", "cancel"]), by: z.string(), at: z.string() })),
  refunded: z.number(),
  warnings: z.array(z.string()),
});
export type Order = z.infer<typeof orderSchema>;

export const newsSchema = z.object({ orders: z.array(orderSchema), changed: z.boolean() });

const refusalSchema = z.object({ reason: z.string(), detail: z.string(), order: orderSchema.nullable() });
export type NoOrder = z.infer<typeof refusalSchema>;

export const getBill = () => ask("/api/cart/preview", billSchema, "POST", {});
/** The kitchen waits, and the dishes go back into the cart. */
export const holdOrder = (id: string, replaceCart = false) => ask(`/api/orders/${id}/hold`, orderSchema, "POST", { replace_cart: replaceCart });
export const goOn = (id: string, startNow = false) => ask(`/api/orders/${id}/go-on`, orderSchema, "POST", { start_now: startNow });
export const cancelOrder = (id: string) => ask(`/api/orders/${id}/cancel`, orderSchema, "POST", {});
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
