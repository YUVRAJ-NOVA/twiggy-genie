import { connection } from "next/server";
import { getAuth } from "@/auth/server";

/** Here an AI app such as Claude reads how people sign in to Twiggy. The library writes it. */
export async function GET(request: Request) {
  await connection();
  return getAuth().handler(request);
}
