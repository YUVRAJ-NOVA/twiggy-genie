import { getAuth } from "@/auth/server";

const handle = (request: Request) => getAuth().handler(request);

export { handle as GET, handle as POST };
