import { askBackendAsMe } from "@/lib/twiggy";

const ACTIONS = ["hold", "go-on", "cancel"];

export async function POST(request: Request, { params }: RouteContext<"/api/orders/[id]/[what]">) {
  const { id, what } = await params;
  if (!ACTIONS.includes(what)) return Response.json({ detail: "Not found." }, { status: 404 });
  return askBackendAsMe(`/api/orders/${encodeURIComponent(id)}/${what}`, request);
}
