import { askBackendAsMe } from "@/lib/twiggy";

export const GET = (request: Request) => askBackendAsMe("/api/chat", request);
/** The answer arrives word by word. */
export const POST = (request: Request) => askBackendAsMe("/api/chat", request, { stream: true });
