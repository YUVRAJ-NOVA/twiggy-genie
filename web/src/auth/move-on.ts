/**
 * An AI app opens this address as a page, so the browser must always move on to our "Allow" page.
 *
 * The sign-in library guesses from the headers whether a script is asking, and then answers with
 * the next address as text. Some browsers and extensions send such headers for a page as well, and
 * the person saw only that text. So for this one address the text becomes a real redirect.
 */
export async function moveOn(request: Request, answer: Response): Promise<Response> {
  if (!new URL(request.url).pathname.endsWith("/oauth2/authorize") || answer.status !== 200) return answer;
  const next: unknown = await answer
    .clone()
    .json()
    .then((said) => said?.redirect === true && said.url)
    .catch(() => null);
  if (typeof next !== "string") return answer;
  const headers = new Headers(answer.headers);
  for (const name of ["content-type", "content-length", "content-encoding"]) headers.delete(name);
  headers.set("location", next);
  headers.set("cache-control", "no-store");
  return new Response(null, { status: 302, headers });
}
