import { z } from "zod";
import { ALLERGENS, DIETS } from "@/kitchen/api";

const profileSchema = z.object({
  diet: z.enum(DIETS).nullable(),
  allergens: z.array(z.enum(ALLERGENS)).nullable(),
  city: z.string().nullable(),
  address: z.string().nullable(),
  lat: z.number().nullable(),
  lng: z.number().nullable(),
  budget: z.number().nullable(),
});
export type Profile = z.infer<typeof profileSchema>;

const keySchema = z.object({
  id: z.string(),
  name: z.string(),
  ending: z.string(),
  expires_at: z.string().nullable(),
  last_used_at: z.string().nullable(),
});
export type Key = z.infer<typeof keySchema>;
const newKeySchema = keySchema.extend({ token: z.string() });
export type NewKey = z.infer<typeof newKeySchema>;

/** Its message can be shown to the person. */
export class Refused extends Error {}

async function ask<T>(path: string, schema: z.ZodType<T>, method = "GET", body?: object): Promise<T> {
  const answer = await fetch(path, {
    method,
    headers: body && { "content-type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (!answer.ok) {
    const { detail } = await answer.json().catch(() => ({}));
    throw new Refused(typeof detail === "string" ? detail : "That did not work. Check it and try again.");
  }
  return schema.parse(answer.status === 204 ? undefined : await answer.json());
}

export const getProfile = () => ask("/api/me", profileSchema);
export const saveProfile = (change: Partial<Profile>) => ask("/api/me", profileSchema, "PATCH", change);
export const getKeys = () => ask("/api/tokens", z.array(keySchema));
export const makeKey = (name: string, days: number | null) => ask("/api/tokens", newKeySchema, "POST", { name, days });
export const removeKey = (id: string) => ask(`/api/tokens/${id}`, z.undefined(), "DELETE");
