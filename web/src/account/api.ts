import { z } from "zod";
import { ALLERGENS, DIETS, type Allergen, type Diet } from "@/kitchen/api";

const placeSchema = z.object({
  city: z.string(),
  address: z.string().nullable(),
  lat: z.number().nullable(),
  lng: z.number().nullable(),
});

const profileSchema = z.object({
  diet: z.enum(DIETS).nullable(),
  allergens: z.array(z.enum(ALLERGENS)).nullable(),
  city: z.string().nullable(),
  address: z.string().nullable(),
  lat: z.number().nullable(),
  lng: z.number().nullable(),
  budget: z.number().nullable(),
  places: z.array(placeSchema),
});
export type Profile = z.infer<typeof profileSchema>;

/**
 * Allergens are only ever added. To allow one again, loosen the diet or move to another city,
 * `leaving` must name what is given up; the server refuses it otherwise.
 */
export type ProfileChange = Partial<Omit<Profile, "places">> & {
  leaving?: { allergens?: Allergen[]; diet?: Diet; city?: string };
};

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

/** An AI app that signed in, such as Claude. Its name is where it lives, for example claude.ai. */
const appSchema = z.object({ id: z.string(), name: z.string(), connected_at: z.string(), last_used_at: z.string().nullable() });
export type App = z.infer<typeof appSchema>;

const eventSchema = z.object({ at: z.string(), kind: z.string(), what: z.string(), by: z.string() });
export type Event = z.infer<typeof eventSchema>;

/** Its message can be shown to the person. */
export class Refused extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly nearestCity: string | null = null,
    /** Everything the server said. */
    readonly body: unknown = null,
  ) {
    super(message);
  }
}

export async function ask<T>(path: string, schema: z.ZodType<T>, method = "GET", body?: object): Promise<T> {
  const answer = await fetch(path, {
    method,
    headers: body && { "content-type": "application/json" },
    body: body && JSON.stringify(body),
    // One stuck request must not hold up the next ones, and never waits for ever.
    cache: "no-store",
    signal: AbortSignal.timeout(25_000),
  });
  if (!answer.ok) {
    const said = await answer.json().catch(() => ({}));
    const { detail, nearest_city } = said;
    throw new Refused(
      typeof detail === "string" ? detail : "That did not work. Check it and try again.",
      answer.status,
      typeof nearest_city === "string" ? nearest_city : null,
      said,
    );
  }
  return schema.parse(answer.status === 204 ? undefined : await answer.json());
}

export const getProfile = () => ask("/api/me", profileSchema);
export const saveProfile = (change: ProfileChange) => ask("/api/me", profileSchema, "PATCH", change);
export const getHistory = () => ask("/api/history", z.array(eventSchema));
export const getKeys = () => ask("/api/tokens", z.array(keySchema));
export const makeKey = (name: string, days: number | null) => ask("/api/tokens", newKeySchema, "POST", { name, days });
export const removeKey = (id: string) => ask(`/api/tokens/${id}`, z.undefined(), "DELETE");
export const getApps = () => ask("/api/apps", z.array(appSchema));
export const removeApp = (id: string) => ask(`/api/apps/${encodeURIComponent(id)}`, z.undefined(), "DELETE");
