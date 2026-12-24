import { askBackendAsMe } from "@/lib/twiggy";

const handle = (request: Request) => askBackendAsMe("/api/orders", request);

export { handle as GET, handle as POST };
