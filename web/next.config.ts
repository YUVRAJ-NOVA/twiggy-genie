import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Backend and website share one .env file in the project folder. On a server it does not exist;
// there the values come from the hosting service, which always win over the file.
const sharedEnv = path.join(import.meta.dirname, "..", ".env");
if (existsSync(sharedEnv)) process.loadEnvFile(sharedEnv);

const nextConfig: NextConfig = {
  // The floating badge covers the dock on phones. Errors still show.
  devIndicators: false,
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
