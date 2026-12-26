import { z } from "zod";
import { ask } from "@/account/api";
import { ALLERGENS, type Allergen, type Diet } from "@/kitchen/api";

const partySchema = z.object({
  host_name: z.string(),
  city: z.string(),
  is_open: z.boolean(),
  busy: z.boolean(),
  restaurant: z.string().nullable(),
  /** The first one is the host, without an id. */
  people: z.array(z.object({ id: z.string().nullable(), name: z.string(), done: z.boolean(), you: z.boolean() })),
  plates: z.array(z.object({ who: z.string().nullable(), dish_id: z.string().nullable(), name: z.string(), food: z.string(), quantity: z.number(), price: z.number() })),
  menu: z.array(
    z.object({
      id: z.string(),
      food: z.string(),
      name: z.string(),
      price: z.number(),
      minutes: z.number(),
      spice: z.number(),
      veg_type: z.enum(["veg", "egg", "nonveg"]),
      good_for_all: z.boolean(),
    }),
  ),
  not_for_you: z.array(z.object({ food: z.string(), name: z.string(), allergens: z.array(z.enum(ALLERGENS)) })),
  order: z.object({ status: z.enum(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]), minutes_left: z.number() }).nullable(),
});
export type PartyView = z.infer<typeof partySchema>;
export type Choice = PartyView["menu"][number];
export const readParty = (json: string) => partySchema.parse(JSON.parse(json));

const invitationSchema = z.object({ host_name: z.string(), restaurant: z.string().nullable(), city: z.string(), friends: z.number() });

const at = (code: string, path = "") => `/api/parties/${encodeURIComponent(code)}${path}`;
export const liveAt = (code: string) => at(code, "/live");
export const getInvitation = (code: string) => ask(at(code, "/invitation"), invitationSchema);
export const getParty = (code: string) => ask(at(code), partySchema);
export const joinAsGuest = (code: string, name: string, diet: Diet, allergens: Allergen[]) => ask(at(code, "/guests"), z.undefined(), "POST", { name, diet, allergens });
export const joinAsMe = (code: string, name: string) => ask(at(code, "/seat"), partySchema, "POST", { name });
export const choose = (code: string, dish: string, quantity: number) => ask(at(code, `/dishes/${dish}`), partySchema, "PUT", { quantity });
export const sayDone = (code: string, done: boolean) => ask(at(code, "/done"), partySchema, "PUT", { done });
