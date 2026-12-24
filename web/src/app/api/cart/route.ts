import { askBackendAsMe } from "@/lib/twiggy";

const handle = (request: Request) => askBackendAsMe("/api/cart", request);

export { handle as GET, handle as DELETE };
