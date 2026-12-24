import { askBackendAsMe } from "@/lib/twiggy";

/** Stays open. The backend ends it before the login proof runs out, and the browser comes back. */
export const GET = (request: Request) => askBackendAsMe("/api/live", request, { stream: true });
