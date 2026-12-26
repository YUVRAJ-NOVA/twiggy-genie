import { askBackendAsMe } from "@/lib/twiggy";

export async function DELETE(request: Request, { params }: RouteContext<"/api/party/friends/[friend]/dishes/[id]">) {
  const { friend, id } = await params;
  return askBackendAsMe(`/api/party/friends/${encodeURIComponent(friend)}/dishes/${encodeURIComponent(id)}`, request);
}
