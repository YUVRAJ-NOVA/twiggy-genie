import { askBackendAsFriend, partyPath } from "@/lib/twiggy";

/** Stays open, and brings the whole page again at every change. */
export async function GET(request: Request, { params }: RouteContext<"/api/parties/[code]/live">) {
  return askBackendAsFriend(`${partyPath((await params).code)}/live`, request, { stream: true });
}
