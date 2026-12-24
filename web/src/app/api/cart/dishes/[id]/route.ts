import { askBackendAsMe } from "@/lib/twiggy";

export async function PUT(request: Request, { params }: RouteContext<"/api/cart/dishes/[id]">) {
  const { id } = await params;
  return askBackendAsMe(`/api/cart/dishes/${encodeURIComponent(id)}`, request);
}
