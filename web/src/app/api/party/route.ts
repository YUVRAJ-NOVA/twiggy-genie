import { askBackendAsMe } from "@/lib/twiggy";

const handle = (request: Request) => askBackendAsMe("/api/party", request);

export { handle as POST, handle as DELETE };
