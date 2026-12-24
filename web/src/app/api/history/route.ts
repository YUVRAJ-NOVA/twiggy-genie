import { askBackendAsMe } from "@/lib/twiggy";

export const GET = (request: Request) => askBackendAsMe("/api/history", request);
