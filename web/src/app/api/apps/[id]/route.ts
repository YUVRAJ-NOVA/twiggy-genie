import { askBackendAsMe } from "@/lib/twiggy";

export async function DELETE(request: Request, { params }: RouteContext<"/api/apps/[id]">) {
  const { id } = await params;
  return askBackendAsMe(`/api/apps/${encodeURIComponent(id)}`, request);
}
