import "server-only";
import { fetchClientMetadataResource } from "@better-auth/cimd/node";
import { betterAuth } from "better-auth";
import { createAuthMiddleware } from "better-auth/api";
import { Pool } from "pg";
import { refuseLeakedPasswords } from "./leaked-password";
import { authOptions } from "./options";
import { keepSharedLogins } from "./shared";

function required(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`${name} is empty. Run: pnpm db:setup`);
  return value;
}

/** Neon writes "require", but means what the driver calls "verify-full": check who answers. */
const databaseUrl = () => required("TWIGGY_DATABASE_URL").replace(/^["']|["']$/g, "").replace("sslmode=require", "sslmode=verify-full");

/** Vercel gives only the name of the website, such as "twiggy-genie.vercel.app". */
function ownAddress(): string {
  const { TWIGGY_WEB_URL, VERCEL_PROJECT_PRODUCTION_URL } = process.env;
  if (TWIGGY_WEB_URL) return TWIGGY_WEB_URL.replace(/\/+$/, "");
  return VERCEL_PROJECT_PRODUCTION_URL ? `https://${VERCEL_PROJECT_PRODUCTION_URL}` : "http://localhost:3000";
}

function create() {
  const site = ownAddress();
  return betterAuth({
    ...authOptions(site, fetchClientMetadataResource),
    baseURL: site,
    secret: required("TWIGGY_AUTH_SECRET"),
    trustedOrigins: process.env.NODE_ENV === "development" ? [site, "http://127.0.0.1:3000"] : [site],
    hooks: {
      before: createAuthMiddleware(async (context) => {
        await keepSharedLogins(context);
        await refuseLeakedPasswords(context);
      }),
    },
    database: new Pool({ connectionString: databaseUrl(), max: 5 }),
  });
}

// One instance, also after a hot reload. Made on first use, so a build needs no database.
const kept = globalThis as { twiggyAuth?: ReturnType<typeof create> };
export const getAuth = () => (kept.twiggyAuth ??= create());
