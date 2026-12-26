import { askBackendAsFriend, partyPath } from "@/lib/twiggy";

export async function PUT(request: Request, { params }: RouteContext<"/api/parties/[code]/dishes/[id]">) {
  const { code, id } = await params;
  return askBackendAsFriend(`${partyPath(code)}/dishes/${encodeURIComponent(id)}`, request);
}
