import type { UIMessage } from "ai";
import { z } from "zod";
import { ask } from "@/account/api";
import { ALLERGENS, DIETS, dishSchema } from "@/kitchen/api";

const stepSchema = z.object({
  tool: z.string(),
  input: z.record(z.string(), z.unknown()),
  state: z.enum(["running", "done", "refused"]),
  label: z.string(),
  ms: z.number(),
});
export type Step = z.infer<typeof stepSchema>;

const cardSchema = z.object({
  dish_id: z.string(),
  food: z.string(),
  name: z.string(),
  price: z.number(),
  minutes: z.number(),
  spice: z.number(),
  rating: z.number(),
  restaurant: z.string().nullable(),
  misses: z.array(z.string()),
});
export type Card = z.infer<typeof cardSchema>;

const billSchema = z.object({
  confirmation_id: z.string(),
  until: z.string(),
  restaurant: z.string(),
  lines: z.array(z.object({ dish_id: z.string(), food: z.string(), name: z.string(), quantity: z.number(), line_total: z.number() })),
  total: z.number(),
  minutes: z.number(),
  difference: z.number().nullable(),
  warnings: z.array(z.string()),
});
export type ChatBill = z.infer<typeof billSchema>;

const ideaSchema = z.object({ text: z.string(), food: z.string().nullable() });
export type Idea = z.infer<typeof ideaSchema>;

const changeSchema = z.object({
  city: z.string().optional(),
  diet: z.enum(DIETS).optional(),
  avoid: z.array(z.enum(ALLERGENS)).optional(),
  allow: z.array(z.enum(ALLERGENS)).optional(),
  budget: z.number().optional(),
  no_budget: z.boolean().optional(),
});
/** One choice about the profile. The server decides if it still needs a yes. */
export type Choice = z.infer<typeof changeSchema>;

const askSchema = z.object({
  question: z.string(),
  // The id of a yes-or-no question.
  yes: z.string().nullable(),
  options: z.array(ideaSchema.extend({ change: changeSchema.optional() })),
});
export type Question = z.infer<typeof askSchema>;

const rowsSchema = z.object({
  rows: z.array(z.object({ what: z.enum(["city", "address", "diet", "avoid", "allow", "budget"]), from: z.string().nullable(), to: z.string().nullable() })),
  done: z.boolean(),
});
export type Rows = z.infer<typeof rowsSchema>;

const formSchema = z.object({ kind: z.enum(["address", "name"]), id: z.string(), value: z.string(), city: z.string().nullable() });
export type Form = z.infer<typeof formSchema>;

const PAGES = ["me", "orders", "assistants", "changes", "help", "friends", "password", "sign_out", "delete_account"] as const;
export type Page = (typeof PAGES)[number];

const LANGUAGES = ["en", "hinglish", "hi"] as const;
export type Language = (typeof LANGUAGES)[number];

/** Everything that Genie can put on the page. Anything else in a stream is refused. */
export const dataSchemas = {
  steps: z.array(stepSchema),
  dishes: z.array(cardSchema),
  bill: billSchema,
  ask: askSchema,
  order: z.object({ order_id: z.string() }),
  change: rowsSchema,
  form: formSchema,
  page: z.object({ page: z.enum(PAGES) }),
  restaurants: z.array(z.object({ name: z.string(), cuisine: z.string(), rating: z.number(), dishes: z.number() })),
  next: z.array(z.string()),
  // Missing means English.
  language: z.enum(LANGUAGES),
  // The message before this one had a secret in it.
  hidden: z.boolean(),
};
type Data = { [K in keyof typeof dataSchemas]: z.infer<(typeof dataSchemas)[K]> };

export const costSchema = z.object({ model: z.string().nullable(), calls: z.number(), milliseconds: z.number() });
export type GenieMessage = UIMessage<z.infer<typeof costSchema>, Data>;

/** One part of a message, for example the bill. There is at most one of each kind. */
export function dataOf<K extends keyof Data>(message: GenieMessage, kind: K): Data[K] | undefined {
  const part = message.parts.find((p) => p.type === `data-${kind}`);
  return part && "data" in part ? (part.data as Data[K]) : undefined;
}
export const textOf = (message: GenieMessage) => message.parts.map((p) => (p.type === "text" ? p.text : "")).join("");

/** One dish for this hour or this weather. Without a sky, the clock is the reason. */
const rightNowSchema = z.object({ why: z.string(), sky: z.enum(["rain", "hot", "cold", "mild"]).nullable(), dish: dishSchema });
export type RightNow = z.infer<typeof rightNowSchema>;

const helloSchema = z.object({ hello: z.string(), now: rightNowSchema.nullable(), starters: z.array(ideaSchema) });

const partSchema = z.union([
  z.object({ type: z.literal("text"), text: z.string() }),
  ...Object.entries(dataSchemas).map(([kind, data]) => z.object({ type: z.literal(`data-${kind}`), id: z.string(), data })),
]);
const conversationSchema = helloSchema.extend({
  messages: z.array(z.object({ id: z.string(), by: z.enum(["person", "genie"]), parts: z.array(partSchema) })),
});

export const getHello = (city: string, diet: string) => ask(`/api/hello?${new URLSearchParams({ city, diet })}`, helloSchema);

export async function getConversation() {
  const { messages, ...hello } = await ask("/api/chat", conversationSchema);
  return {
    ...hello,
    messages: messages.map(({ id, by, parts }) => ({ id, role: by === "person" ? "user" : "assistant", parts }) as GenieMessage),
  };
}

/** What the person did. The server keeps the conversation, so nothing else is sent. */
export type Said =
  // Early: spoken before the last answer was there, so it cannot be a yes to it.
  | { text: string; early?: boolean }
  | { dish_id: string }
  | { answer: boolean; question: string; edited?: string }
  | { change: Choice }
  | { again: string };
