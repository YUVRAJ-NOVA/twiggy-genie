import { APIError, createAuthMiddleware, getSessionFromCtx } from "better-auth/api";

/** The test logins in the README. Many people use them at once, see backend/scripts/demo_people.py. */
const SHARED = "@demo.twiggy.example";
/** Whoever does one of these would lock everyone else out. */
const LOCKS_OTHERS_OUT = new Set(["/change-password", "/set-password", "/delete-user", "/update-user", "/change-email", "/revoke-sessions", "/revoke-other-sessions", "/revoke-session"]);

export const isShared = (email: string) => email.toLowerCase().endsWith(SHARED);
export const mayLockOut = (path: string) => LOCKS_OTHERS_OUT.has(path);

type Context = Parameters<Parameters<typeof createAuthMiddleware>[0]>[0];

export async function keepSharedLogins(context: Context) {
  if (!mayLockOut(context.path)) return;
  const session = await getSessionFromCtx(context);
  if (session && isShared(session.user.email)) {
    throw new APIError("FORBIDDEN", { code: "SHARED_ACCOUNT", message: "This is a shared test account." });
  }
}
