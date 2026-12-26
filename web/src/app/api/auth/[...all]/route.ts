import { moveOn } from "@/auth/move-on";
import { getAuth } from "@/auth/server";

const handle = async (request: Request) => moveOn(request, await getAuth().handler(request));

export { handle as GET, handle as POST };
