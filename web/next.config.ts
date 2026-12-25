import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Backend and website share one .env file in the project folder. On a server it does not exist;
// there the values come from the hosting service, which always win over the file.
const sharedEnv = path.join(import.meta.dirname, "..", ".env");
if (existsSync(sharedEnv)) process.loadEnvFile(sharedEnv);

const developing = process.env.NODE_ENV === "development";

// What a browser may do on our pages. If a bug ever lets someone add their own code, it still
// cannot load a script from elsewhere, send data to another website or put us inside a fake page.
const rules = [
  "default-src 'self'",
  // Next.js writes small scripts into the page itself, which needs 'unsafe-inline'.
  // 'wasm-unsafe-eval' lets the small speech model run (src/genie/ear). It does not allow eval().
  `script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'${developing ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${developing ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  ...(developing ? [] : ["upgrade-insecure-requests"]),
];

const headers = {
  "Content-Security-Policy": rules.join("; "),
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "geolocation=(self), camera=(), microphone=(self), payment=(), usb=()",
  "Cross-Origin-Opener-Policy": "same-origin",
  ...(developing ? {} : { "Strict-Transport-Security": "max-age=63072000; includeSubDomains" }),
};

const nextConfig: NextConfig = {
  poweredByHeader: false,
  headers: async () => [
    { source: "/:path*", headers: Object.entries(headers).map(([key, value]) => ({ key, value })) },
  ],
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
