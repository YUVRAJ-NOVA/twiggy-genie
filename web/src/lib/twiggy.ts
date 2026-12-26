import "server-only";
import { cookies } from "next/headers";
import { connection } from "next/server";
import { isAPIError } from "better-auth/api";
import { getSessionCookie } from "better-auth/cookies";
import { getAuth } from "@/auth/server";
import { HOME_HEADER } from "@/kitchen/api";

// 127.0.0.1 instead of "localhost": Windows may try IPv6 first and wait.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
/** The address may have a folder of its own, so a path is added to it and never replaces it. */
export const backend = (path: string) => new URL(path.replace(/^\//, ""), BACKEND_URL.replace(/\/?$/, "/"));

// After a quiet hour the server and the database have to wake up first.
const LONGEST_WAIT = 20_000;
const LARGEST_BODY = 10_000;

export const say = (status: number, detail: string) => Response.json({ detail }, { status });

type Options = { stream?: boolean };

/** Passes a browser request to the backend, so its address never reaches the browser. */
export async function askBackend(path: string, request: Request, headers: HeadersInit = {}, { stream }: Options = {}): Promise<Response> {
  const url = backend(path);
  url.search = new URL(request.url).search;
  const home = request.headers.get(HOME_HEADER);
  const body = ["GET", "HEAD", "DELETE"].includes(request.method) ? undefined : await request.text();
  if (body && body.length > LARGEST_BODY) return say(413, "That is too long.");
  try {
    const answer = await fetch(url, {
      method: request.method,
      body,
      headers: { ...(body ? { "content-type": "application/json" } : {}), ...(home ? { [HOME_HEADER]: home } : {}), ...headers },
      cache: "no-store",
      // A stream ends when the browser leaves. Everything else must answer soon.
      signal: stream ? request.signal : AbortSignal.timeout(LONGEST_WAIT),
    });
    return new Response(answer.status === 204 ? null : answer.body, {
      status: answer.status,
      headers: {
        "content-type": stream && answer.ok ? "text/event-stream" : "application/json",
        "cache-control": "no-store, no-transform",
        // Some servers in between collect an answer before they pass it on.
        ...(stream && { "x-accel-buffering": "no" }),
      },
    });
  } catch {
    return say(503, "The kitchen is not answering.");
  }
}

const REMEMBER = 60_000;
const passes = new Map<string, { token: string; until: number }>();

/**
 * Proves to the backend who is signed in. Making a new pass takes three trips to the database, so
 * looking around and filling the cart use the same one for a minute. Everything that matters, such
 * as an order, a key or the profile, checks the login again each time.
 */
async function passFor(request: Request, mayRemember: boolean): Promise<string> {
  const cookie = getSessionCookie(request);
  const known = mayRemember && cookie ? passes.get(cookie) : undefined;
  if (known && known.until > Date.now()) return known.token;
  const { token } = await getAuth().api.getToken({ headers: request.headers });
  if (cookie) {
    for (const [old, { until }] of passes) if (until <= Date.now()) passes.delete(old);
    passes.set(cookie, { token, until: Date.now() + REMEMBER });
  }
  return token;
}

/** Another website must not be able to send changes with this person's cookie. */
const fromElsewhere = (request: Request) => request.method !== "GET" && request.headers.get("sec-fetch-site") !== "same-origin";
const ELSEWHERE = "This request came from another website.";

/** The same, for the person who is signed in. They get a pass that works for 5 minutes. */
export async function askBackendAsMe(path: string, request: Request, options?: Options): Promise<Response> {
  // Personal answers are made for each request, never while building the website.
  await connection();
  if (fromElsewhere(request)) return say(403, ELSEWHERE);
  let token: string;
  try {
    token = await passFor(request, request.method === "GET" || path.startsWith("/api/cart") || path.includes("/dishes/"));
  } catch (problem) {
    if (isAPIError(problem) && problem.statusCode === 401) return say(401, "Sign in first.");
    console.error(problem);
    return say(503, "The kitchen is not answering.");
  }
  return askBackend(path, request, { authorization: `Bearer ${token}` }, options);
}

const FRIEND = "twiggy_friend";
const ONE_DAY = 24 * 60 * 60;

/** Where the browser sends the key of a guest: to this one party and nowhere else. */
export const partyPath = (code: string) => `/api/parties/${encodeURIComponent(code)}`;

/**
 * For a friend at a party. Someone without an account got a key at the door. It sits in a cookie
 * that no script can read. Everyone else is signed in.
 */
export async function askBackendAsFriend(path: string, request: Request, options?: Options): Promise<Response> {
  await connection();
  const key = (await cookies()).get(FRIEND)?.value;
  if (!key) return askBackendAsMe(path, request, options);
  if (fromElsewhere(request)) return say(403, ELSEWHERE);
  return askBackend(path, request, { authorization: `Bearer ${key}` }, options);
}

/** Lets someone without an account in. Their key goes into the cookie, never to the page. */
export async function letGuestIn(code: string, request: Request): Promise<Response> {
  await connection();
  if (fromElsewhere(request)) return say(403, ELSEWHERE);
  const answer = await askBackend(`${partyPath(code)}/guests`, request);
  if (!answer.ok) return answer;
  const { key } = (await answer.json()) as { key: string };
  const secure = process.env.NODE_ENV === "production";
  (await cookies()).set(FRIEND, key, { httpOnly: true, sameSite: "lax", secure, path: partyPath(code), maxAge: ONE_DAY });
  return new Response(null, { status: 204 });
}
