import { askBackendAsMe } from "@/lib/twiggy";

const handle = (request: Request) => askBackendAsMe("/api/me", request);

export { handle as GET, handle as PATCH };
