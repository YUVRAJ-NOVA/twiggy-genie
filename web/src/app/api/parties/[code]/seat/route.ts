import { askBackendAsMe, partyPath } from "@/lib/twiggy";

/** For someone with an account. */
export async function POST(request: Request, { params }: RouteContext<"/api/parties/[code]/seat">) {
  return askBackendAsMe(`${partyPath((await params).code)}/seat`, request);
}
