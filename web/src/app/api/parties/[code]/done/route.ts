import { askBackendAsFriend, partyPath } from "@/lib/twiggy";

export async function PUT(request: Request, { params }: RouteContext<"/api/parties/[code]/done">) {
  return askBackendAsFriend(`${partyPath((await params).code)}/done`, request);
}
