import { askBackendAsMe } from "@/lib/twiggy";

export async function DELETE(request: Request, { params }: RouteContext<"/api/party/friends/[friend]">) {
  const { friend } = await params;
  return askBackendAsMe(`/api/party/friends/${encodeURIComponent(friend)}`, request);
}
