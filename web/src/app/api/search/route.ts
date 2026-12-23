import { askBackend } from "@/lib/twiggy";

export const GET = (request: Request) => askBackend("/api/search", request);
