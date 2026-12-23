import type { BetterAuthOptions } from "better-auth";
import { jwt } from "better-auth/plugins/jwt";

/** The backend accepts only tokens made for it by this website. */
export const TOKEN_ISSUER = "twiggy-web";
export const TOKEN_AUDIENCE = "twiggy-backend";

const times = { createdAt: "created_at", updatedAt: "updated_at" };

/** What sign-in looks like and where it is stored. The tables are created by our own migrations. */
export const authOptions = {
  appName: "Twiggy Genie",
  emailAndPassword: { enabled: true, minPasswordLength: 10, maxPasswordLength: 128 },
  user: {
    modelName: "auth_users",
    fields: { emailVerified: "email_verified", ...times },
    deleteUser: { enabled: true },
  },
  session: {
    modelName: "auth_sessions",
    fields: { userId: "user_id", expiresAt: "expires_at", ipAddress: "ip_address", userAgent: "user_agent", ...times },
    expiresIn: 60 * 60 * 24 * 30,
  },
  account: {
    modelName: "auth_accounts",
    fields: {
      userId: "user_id",
      accountId: "account_id",
      providerId: "provider_id",
      accessToken: "access_token",
      refreshToken: "refresh_token",
      idToken: "id_token",
      accessTokenExpiresAt: "access_token_expires_at",
      refreshTokenExpiresAt: "refresh_token_expires_at",
      ...times,
    },
  },
  verification: { modelName: "auth_verifications", fields: { expiresAt: "expires_at", ...times } },
  // Kept in the database, so it still works when the website runs on many servers.
  rateLimit: { storage: "database", modelName: "auth_rate_limits", fields: { lastRequest: "last_request" } },
  plugins: [
    jwt({
      jwks: { keyPairConfig: { alg: "EdDSA", crv: "Ed25519" } },
      jwt: {
        issuer: TOKEN_ISSUER,
        audience: TOKEN_AUDIENCE,
        expirationTime: "5m",
        definePayload: () => ({}), // The user id is enough. No name or email leaves this website.
      },
      disableSettingJwtHeader: true,
      schema: {
        jwks: {
          modelName: "auth_keys",
          fields: { publicKey: "public_key", privateKey: "private_key", createdAt: "created_at", expiresAt: "expires_at" },
        },
      },
    }),
  ],
} satisfies BetterAuthOptions;
