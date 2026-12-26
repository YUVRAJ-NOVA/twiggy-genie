import { z } from "zod";

export const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "egg", "soy", "shellfish"] as const;
export const DIETS = ["veg", "jain", "eggetarian", "nonveg"] as const;
export type Allergen = (typeof ALLERGENS)[number];
export type Diet = (typeof DIETS)[number];

export const ALLERGEN_LABEL: Record<Allergen, string> = {
  peanut: "Peanut",
  tree_nut: "Nuts",
  dairy: "Dairy",
  gluten: "Gluten",
  egg: "Egg",
  soy: "Soy",
  shellfish: "Shellfish",
};

export const DIET_LABEL: Record<Diet, string> = {
  veg: "Veg",
  jain: "Jain",
  eggetarian: "Veg+egg",
  nonveg: "Non-veg",
};

export const dishSchema = z.object({
  id: z.string(),
  food: z.string(),
  name: z.string(),
  restaurant: z.string(),
  price: z.number(),
  minutes: z.number(),
  spice: z.number(),
  rating: z.number(),
  veg_type: z.enum(["veg", "egg", "nonveg"]),
  allergens: z.array(z.enum(ALLERGENS)),
});
export type PlateDish = z.infer<typeof dishSchema>;

export const SIZES = ["regular", "large", "combo", "special"] as const;
/** The size is part of the name in the data. About one dish in four has none. */
const choiceSchema = dishSchema.extend({ size: z.enum(SIZES).nullable() });
export type Choice = z.infer<typeof choiceSchema>;

const plateSchema = z.object({ dishes: z.array(dishSchema), exact_spice: z.boolean() });

const foodSchema = z.object({
  food: z.string(),
  name: z.string(),
  blocked: z.enum(["diet", "allergen", "not_here"]).nullable(),
  blocked_by: z.array(z.enum(ALLERGENS)),
  from_price: z.number().nullable(),
});
export type FoodCard = z.infer<typeof foodSchema>;

const restaurantSchema = z.object({
  id: z.string(),
  name: z.string(),
  cuisine: z.string(),
  rating: z.number(),
  open_hours: z.string(),
  price_band: z.number(),
  is_open: z.boolean(),
  distance_km: z.number(),
});
export type RestaurantFacts = z.infer<typeof restaurantSchema>;
const restaurantCardSchema = restaurantSchema.extend({ dishes: z.number(), pictures: z.array(z.string()) });
export type RestaurantCard = z.infer<typeof restaurantCardSchema>;

const menuSchema = restaurantSchema.extend({
  foods: z.array(
    foodSchema.omit({ from_price: true }).extend({ choices: z.array(choiceSchema) }),
  ),
  elsewhere: z.array(choiceSchema),
});
export type Menu = z.infer<typeof menuSchema>;

const foundSchema = z.object({
  name: z.string(),
  dishes: z.array(dishSchema.omit({ restaurant: true })),
});
const namesSchema = z.array(z.object({ id: z.string(), name: z.string(), city: z.string() }));

const searchSchema = z.object({
  matches: z.number(),
  restaurants: z.array(foundSchema),
  alternatives: z.array(foundSchema),
  similar_restaurants: namesSchema,
  closed_now: namesSchema,
  hidden_for_safety: z.object({ diet: z.number(), allergens: z.partialRecord(z.enum(ALLERGENS), z.number()) }),
  other_cities: z.array(z.object({ city: z.string(), matches: z.number(), km: z.number() })),
  suggestions: z.array(z.object({ text: z.string(), food: z.string().nullable() })),
  change_one_limit: z.array(z.object({ limit: z.string(), value: z.number().nullable() })),
  understood: z.object({
    foods: z.array(z.string()),
    read_as: z.array(z.string()),
    all_words_matched: z.boolean(),
    max_price: z.number().nullable(),
    max_minutes: z.number().nullable(),
    sort: z.enum(["best", "cheapest", "fastest", "spiciest", "top_rated"]).nullable(),
    light: z.boolean(),
    size: z.enum(SIZES).nullable(),
    unknown_words: z.array(z.string()),
    diet: z.enum(DIETS).nullable(),
    spicy: z.boolean().nullable(),
    avoid: z.array(z.enum(ALLERGENS)),
    cannot_check: z.array(z.string()),
  }),
});
export type Found = z.infer<typeof searchSchema>;

/** `home` is "lat,lng". It travels in a header, because addresses end up in log files. */
export type Taste = { city: string; diet: Diet; avoid: Allergen[]; home?: string };
export const HOME_HEADER = "twiggy-home";

type Extra = Record<string, string | number | string[] | undefined>;

async function get<T>(path: string, schema: z.ZodType<T>, { home, ...taste }: Taste, extra: Extra = {}, signal?: AbortSignal): Promise<T> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...taste, ...extra })) {
    if (value === undefined) continue;
    for (const one of Array.isArray(value) ? value : [value]) query.append(key, String(one));
  }
  const response = await fetch(`${path}?${query}`, {
    cache: "no-store",
    signal: AbortSignal.any([AbortSignal.timeout(25_000), ...(signal ? [signal] : [])]),
    headers: home ? { [HOME_HEADER]: home } : {},
  });
  if (!response.ok) throw new Error(`Kitchen answered ${response.status}`);
  return schema.parse(await response.json());
}

export const getPlate = (taste: Taste, extra: Extra, signal?: AbortSignal) => get("/api/plate", plateSchema, taste, extra, signal);
export const getFoods = (taste: Taste) => get("/api/foods", z.array(foodSchema), taste);

export const getRestaurants = (taste: Taste) => get("/api/restaurants", z.array(restaurantCardSchema), taste);
/** The whole menu of a restaurant, or of the restaurant that makes this dish. */
export const getMenu = (taste: Taste, id: string) => get(`/api/menu/${id}`, menuSchema, taste);

/** `all` brings every match instead of the best few. */
export const search = (taste: Taste, text: string, all: boolean, signal: AbortSignal) =>
  get(
    "/api/search",
    searchSchema,
    taste,
    { text, typing: "true", ...(all ? { restaurants: 20, dishes_each: 25 } : { restaurants: 8, dishes_each: 2 }) },
    signal,
  );

export async function getCities(): Promise<string[]> {
  const response = await fetch("/api/status");
  if (!response.ok) throw new Error(`Kitchen answered ${response.status}`);
  return z.object({ cities: z.array(z.string()) }).parse(await response.json()).cities;
}
