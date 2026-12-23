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

const dishSchema = z.object({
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

const plateSchema = z.object({ dishes: z.array(dishSchema), exact_spice: z.boolean() });

const foodSchema = z.object({
  food: z.string(),
  name: z.string(),
  blocked: z.enum(["diet", "allergen", "not_here"]).nullable(),
  blocked_by: z.array(z.enum(ALLERGENS)),
  from_price: z.number().nullable(),
});
export type FoodCard = z.infer<typeof foodSchema>;

export type Taste = { city: string; diet: Diet; avoid: Allergen[] };

type Extra = Record<string, string | number | string[] | undefined>;

async function get<T>(path: string, schema: z.ZodType<T>, taste: Taste, extra: Extra = {}): Promise<T> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...taste, ...extra })) {
    if (value === undefined) continue;
    for (const one of Array.isArray(value) ? value : [value]) query.append(key, String(one));
  }
  const response = await fetch(`${path}?${query}`);
  if (!response.ok) throw new Error(`Kitchen answered ${response.status}`);
  return schema.parse(await response.json());
}

export const getPlate = (taste: Taste, extra: Extra) => get("/api/plate", plateSchema, taste, extra);
export const getFoods = (taste: Taste) => get("/api/foods", z.array(foodSchema), taste);

export async function getCities(): Promise<string[]> {
  const response = await fetch("/api/status");
  if (!response.ok) throw new Error(`Kitchen answered ${response.status}`);
  return z.object({ cities: z.array(z.string()) }).parse(await response.json()).cities;
}
