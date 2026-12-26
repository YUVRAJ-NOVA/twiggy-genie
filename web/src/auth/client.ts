"use client";

import { oauthProviderClient } from "@better-auth/oauth-provider/client";
import { createAuthClient } from "better-auth/react";

export const auth = createAuthClient({ plugins: [oauthProviderClient()] });
