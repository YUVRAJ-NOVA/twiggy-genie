import "server-only";
import { createHash } from "node:crypto";
import { APIError } from "better-auth/api";

const PLACES: Record<string, "password" | "newPassword"> = {
  "/sign-up/email": "password",
  "/change-password": "newPassword",
};

/**
 * Has this password been stolen from another website before? Only the first 5 letters of its hash
 * are sent, so the service never learns the password (haveibeenpwned.com, "k-anonymity").
 * If the service does not answer, people can still sign up.
 */
export async function isLeaked(password: string): Promise<boolean> {
  const hash = createHash("sha1").update(password).digest("hex").toUpperCase();
  try {
    const answer = await fetch(`https://api.pwnedpasswords.com/range/${hash.slice(0, 5)}`, {
      headers: { "Add-Padding": "true" },
      signal: AbortSignal.timeout(2000),
    });
    if (!answer.ok) return false;
    const line = (await answer.text()).split("\n").find((l) => l.startsWith(hash.slice(5)));
    return Number(line?.split(":")[1] ?? 0) > 0;
  } catch {
    return false;
  }
}

export async function refuseLeakedPasswords(context: { path: string; body?: Record<string, unknown> }) {
  const field = PLACES[context.path];
  const password = field && context.body?.[field];
  if (typeof password === "string" && password.length <= 128 && (await isLeaked(password))) {
    throw new APIError("BAD_REQUEST", { code: "PASSWORD_COMPROMISED", message: "This password was leaked before." });
  }
}
