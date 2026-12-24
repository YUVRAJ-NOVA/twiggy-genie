import { askBackend } from "@/lib/twiggy";

/** Makes a throwaway person for a test and gives back their key. Needs no login. */
export const POST = (request: Request) => askBackend("/api/eval/token", request);
