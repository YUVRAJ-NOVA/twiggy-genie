import { askBackendAsMe } from "@/lib/twiggy";

export async function DELETE(request: Request, { params }: RouteContext<"/api/tokens/[id]">) {
  const { id } = await params;
  return askBackendAsMe(`/api/tokens/${encodeURIComponent(id)}`, request);
}
