import { askBackend } from "@/lib/twiggy";

export const GET = (request: Request) => askBackend("/api/status", request);
