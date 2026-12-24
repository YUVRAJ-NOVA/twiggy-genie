import { askBackendAsMe } from "@/lib/twiggy";

export const POST = (request: Request) => askBackendAsMe("/api/cart/preview", request);
