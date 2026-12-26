import { cimd, type CimdOptions } from "@better-auth/cimd";
import { mcp } from "@better-auth/mcp";
import type { BetterAuthOptions } from "better-auth";
import { jwt } from "better-auth/plugins/jwt";

/** The backend accepts only tokens made for it by this website. */
export const TOKEN_ISSUER = "twiggy-web";
export const TOKEN_AUDIENCE = "twiggy-backend";
/** The only thing an AI app can ever be allowed to do. Must match backend/twiggy/accounts.py. */
export const ORDER_FOOD = "order_food";

const times = { createdAt: "created_at", updatedAt: "updated_at" };

/** Our tables use names such as "user_id" where the library says "userId". */
const table = <Name extends string>(modelName: string, ...names: Name[]) => ({
  modelName,
  fields: Object.fromEntries(names.map((n) => [n, n.replace(/PKCE/, "Pkce").replace(/[A-Z]/g, (l) => `_${l.toLowerCase()}`)])) as Record<Name, string>,
});

const FROM_A_LOGIN = ["clientId", "sessionId", "userId", "referenceId", "authorizationCodeId", "requestedUserInfoClaims", "expiresAt", "createdAt"] as const;

/** Apps such as Claude and ChatGPT that people let in, and what was given to them. */
const APP_TABLES = {
  oauthClient: table(
    "auth_apps",
    ...(["clientId", "clientSecret", "clientDiscoveryId", "skipConsent", "enableEndSession", "subjectType", "clientCredentialsScopes"] as const),
    ...(["userId", "createdAt", "updatedAt", "softwareId", "softwareVersion", "softwareStatement", "redirectUris", "postLogoutRedirectUris"] as const),
    ...(["backchannelLogoutUri", "backchannelLogoutSessionRequired", "tokenEndpointAuthMethod", "applicationType", "jwksUri", "grantTypes"] as const),
    ...(["responseTypes", "requirePKCE", "dpopBoundAccessTokens", "referenceId"] as const),
  ),
  oauthResource: table(
    "auth_app_resources",
    ...(["accessTokenTtl", "refreshTokenTtl", "signingAlgorithm", "signingKeyId", "allowedScopes", "customClaims"] as const),
    ...(["dpopBoundAccessTokensRequired", "createdAt", "updatedAt", "policyVersion"] as const),
  ),
  oauthClientResource: table("auth_app_uses", "clientId", "resourceId", "createdAt"),
  oauthRefreshToken: table("auth_app_refresh_tokens", ...FROM_A_LOGIN, "rotatedAt", "rotationReplayResponse", "rotationReplayExpiresAt", "authTime"),
  oauthAccessToken: table("auth_app_access_tokens", ...FROM_A_LOGIN, "refreshId"),
  oauthConsent: table("auth_app_consents", "clientId", "userId", "referenceId", "requestedUserInfoClaims", "createdAt", "updatedAt"),
  oauthClientAssertion: table("auth_app_assertions", "expiresAt"),
};

/**
 * What sign-in looks like and where it is stored. The tables are created by our own migrations.
 *
 * `fetchAppDocument` reads the page on which an app such as Claude describes itself.
 */
export const authOptions = (site: string, fetchAppDocument: CimdOptions["fetchClientMetadataResource"]) =>
  ({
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
    // An app that sends people here in a wrong way. The page says where to start instead.
    onAPIError: { errorURL: `${site}/connect` },
    // Kept in the database, so it still works when the website runs on many servers.
    rateLimit: { storage: "database", modelName: "auth_rate_limits", fields: { lastRequest: "last_request" } },
    // Only what an AI app needs to connect stays open. The backend shows and removes connections,
    // because removing one must stop it in the same moment.
    disabledPaths: [
      ...["create-client", "get-client", "get-clients", "update-client", "delete-client", "client/rotate-secret", "client/rotate-keys"],
      ...["get-consent", "get-consents", "update-consent", "delete-consent", "userinfo", "introspect", "end-session"],
    ].map((path) => `/oauth2/${path}`),
    plugins: [
      jwt({
        jwks: { keyPairConfig: { alg: "EdDSA", crv: "Ed25519" } },
        jwt: {
          // AI apps read this address and look there for how to sign in.
          issuer: site,
          audience: TOKEN_AUDIENCE,
          expirationTime: "5m",
          // The user id is enough. No name or email leaves this website. The other issuer keeps
          // our own passes apart from what an AI app holds.
          definePayload: () => ({ iss: TOKEN_ISSUER }),
        },
        disableSettingJwtHeader: true,
        schema: {
          jwks: {
            modelName: "auth_keys",
            fields: { publicKey: "public_key", privateKey: "private_key", createdAt: "created_at", expiresAt: "expires_at" },
          },
        },
      }),
      mcp({
        loginPage: "/connect",
        consentPage: "/connect",
        resource: `${site}/mcp`,
        scopes: [ORDER_FOOD, "offline_access"],
        // Always for a person who allowed it. An app never gets in on its own.
        grantTypes: ["authorization_code", "refresh_token"],
        // Claude and ChatGPT describe themselves on their own website (see cimd below). Gemini,
        // Perplexity and Mistral still introduce themselves here first. That gives them nothing
        // yet: the person always sees where the app lives and must allow it.
        allowDynamicClientRegistration: true,
        allowUnauthenticatedClientRegistration: true,
        // Everyone who uses Claude arrives from the same few servers.
        rateLimit: { token: { window: 60, max: 300 }, authorize: { window: 60, max: 60 }, register: { window: 60, max: 20 } },
        schema: APP_TABLES,
      }),
      cimd({ fetchClientMetadataResource: fetchAppDocument, metadataProfile: "mcp-2026-07-28" }),
    ],
  }) satisfies BetterAuthOptions;
