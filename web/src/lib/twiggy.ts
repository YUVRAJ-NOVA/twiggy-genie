import "server-only";

// 127.0.0.1 instead of "localhost": Windows may try IPv6 first and wait.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

/** Passes a browser request to the backend, so its address never reaches the browser. */
export async function askBackend(path: string, request: Request): Promise<Response> {
  const url = new URL(path, BACKEND_URL);
  url.search = new URL(request.url).search;
  try {
    const answer = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(6000) });
    return new Response(answer.body, {
      status: answer.status,
      headers: { "content-type": "application/json", "cache-control": "no-store" },
    });
  } catch {
    return Response.json({ detail: "The kitchen is not answering." }, { status: 503 });
  }
}
