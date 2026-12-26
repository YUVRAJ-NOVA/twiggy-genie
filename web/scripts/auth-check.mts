/** Asks the sign-in library whether our own migrations made exactly the tables it needs. */
import type { BetterAuthOptions } from "better-auth";
import { getMigrations } from "better-auth/db/migration";
import { Pool } from "pg";
import { authOptions } from "../src/auth/options.ts";

const database = new Pool({ connectionString: process.env.TWIGGY_DATABASE_URL });
const site = "http://localhost";
const options: BetterAuthOptions = { ...authOptions(site, fetch), baseURL: site, secret: "only-for-this-check-".repeat(2), database };
const { toBeCreated, toBeAdded } = await getMigrations(options);
await database.end();

const missing = [...toBeCreated, ...toBeAdded].map((t) => `${t.table}: ${Object.keys(t.fields).join(", ")}`);
if (missing.length) {
  console.error(`Missing in the database:\n${missing.join("\n")}`);
  process.exit(1);
}
console.log("The sign-in tables are right.");
