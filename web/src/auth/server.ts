import "server-only";
import { betterAuth } from "better-auth";
import { Pool } from "pg";
import { refuseLeakedPasswords } from "./leaked-password";
import { authOptions } from "./options";

function required(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`${name} is empty. Run: pnpm db:setup`);
  return value;
}

/** Neon writes "require", but means what the driver calls "verify-full": check who answers. */
const databaseUrl = () => required("TWIGGY_DATABASE_URL").replace(/^["']|["']$/g, "").replace("sslmode=require", "sslmode=verify-full");

function create() {
  const site = process.env.TWIGGY_WEB_URL ?? "http://localhost:3000";
  return betterAuth({
    ...authOptions,
    baseURL: site,
    secret: required("TWIGGY_AUTH_SECRET"),
    trustedOrigins: process.env.NODE_ENV === "development" ? [site, "http://127.0.0.1:3000"] : [site],
    hooks: { before: refuseLeakedPasswords },
    database: new Pool({ connectionString: databaseUrl(), max: 5 }),
  });
}

// One instance, also after a hot reload. Made on first use, so a build needs no database.
const kept = globalThis as { twiggyAuth?: ReturnType<typeof create> };
export const getAuth = () => (kept.twiggyAuth ??= create());
