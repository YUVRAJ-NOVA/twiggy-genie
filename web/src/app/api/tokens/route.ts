import { askBackendAsMe } from "@/lib/twiggy";

const handle = (request: Request) => askBackendAsMe("/api/tokens", request);

export { handle as GET, handle as POST };
