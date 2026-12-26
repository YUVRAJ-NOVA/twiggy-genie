import { askBackendAsFriend, partyPath } from "@/lib/twiggy";

export async function GET(request: Request, { params }: RouteContext<"/api/parties/[code]">) {
  return askBackendAsFriend(partyPath((await params).code), request);
}
