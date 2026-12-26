import { askBackend } from "@/lib/twiggy";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return askBackend(`/api/menu/${encodeURIComponent(id)}`, request);
}
