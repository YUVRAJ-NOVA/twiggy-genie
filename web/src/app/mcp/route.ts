import { connection } from "next/server";
import { BACKEND_URL, say } from "@/lib/twiggy";

const LARGEST_CALL = 100_000;
// Only what the MCP protocol needs. Cookies stay out: here a key says who is asking.
const TO_BACKEND = /^(authorization|accept|content-type|last-event-id|mcp-.+)$/;
const TO_ASSISTANT = /^(content-type|cache-control|www-authenticate|allow|vary|mcp-.+|access-control-.+)$/;
const FROM_BROWSER = /^(origin|access-control-request-.+)$/;

const only = (headers: Headers, ...allowed: RegExp[]) => [...headers].filter(([name]) => allowed.some((a) => a.test(name)));

/** The website and the MCP server share one public address: this passes /mcp to the backend. */
async function handle(request: Request) {
  await connection();
  const body = request.method === "POST" ? await request.text() : undefined;
  if (body && body.length > LARGEST_CALL) return say(413, "That is too long.");
  try {
    const answer = await fetch(new URL("/mcp", BACKEND_URL), {
      method: request.method,
      headers: only(request.headers, TO_BACKEND, FROM_BROWSER),
      body,
      cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(60_000)]),
    });
    return new Response(answer.body, { status: answer.status, headers: only(answer.headers, TO_ASSISTANT) });
  } catch {
    return say(503, "The kitchen is not answering.");
  }
}

export { handle as GET, handle as POST, handle as DELETE, handle as OPTIONS };
