import { askBackend, partyPath } from "@/lib/twiggy";

/** Who invites, and from which restaurant. Needs only the link. */
export async function GET(request: Request, { params }: RouteContext<"/api/parties/[code]/invitation">) {
  return askBackend(`${partyPath((await params).code)}/invitation`, request);
}
