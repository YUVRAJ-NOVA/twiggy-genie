import { letGuestIn } from "@/lib/twiggy";

export async function POST(request: Request, { params }: RouteContext<"/api/parties/[code]/guests">) {
  return letGuestIn((await params).code, request);
}
