import { ApiError, base64url, callJson, sha256, UserError } from "./lib";

export type ProviderId = "google" | "x" | "instagram" | "tiktok";
export interface AppKeys {
  id: string;
  secret: string;
}
export interface Tokens {
  access: string;
  refresh?: string;
  expires: number; // ms
  obtained: number; // ms
  scope?: string;
}
export interface Account {
  user: string;
  name: string;
}

interface Provider {
  name: string;
  idLabel: string;
  console: string;
  authorize(app: AppKeys, redirect: string, state: string, challenge: string): string;
  exchange(app: AppKeys, redirect: string, code: string, verifier: string): Promise<Tokens>;
  refresh(app: AppKeys, tokens: Tokens): Promise<Tokens>;
  account(access: string): Promise<Account>;
}

const form = (fields: Record<string, string>, headers: Record<string, string> = {}): RequestInit => ({
  method: "POST",
  headers: { ...headers, "content-type": "application/x-www-form-urlencoded" },
  body: new URLSearchParams(fields).toString(),
});

function tokens(raw: any, previous?: Tokens): Tokens {
  if (!raw.access_token) {
    // TikTok reports errors with status 200.
    throw new ApiError("Sign-in", 400, raw.error_description ?? raw.error ?? "no access token");
  }
  return {
    access: raw.access_token,
    refresh: raw.refresh_token ?? previous?.refresh,
    expires: Date.now() + (raw.expires_in ?? 3600) * 1000,
    obtained: Date.now(),
    scope: raw.scope ?? previous?.scope,
  };
}

const link = (url: string, query: Record<string, string>) => `${url}?${new URLSearchParams(query)}`;
const bearer = (access: string) => ({ headers: { authorization: `Bearer ${access}` } });

const GOOGLE_SCOPES = [
  "openid",
  "email",
  "https://www.googleapis.com/auth/gmail.modify",
  "https://www.googleapis.com/auth/drive.readonly",
  "https://www.googleapis.com/auth/drive.file",
  "https://www.googleapis.com/auth/youtube.upload",
  "https://www.googleapis.com/auth/youtube.readonly",
];
const X_SCOPES = ["tweet.read", "tweet.write", "users.read", "media.write", "offline.access"];

const googleToken = "https://oauth2.googleapis.com/token";
const xToken = "https://api.x.com/2/oauth2/token";
const xBasic = (app: AppKeys) => ({ authorization: `Basic ${Buffer.from(`${app.id}:${app.secret}`).toString("base64")}` });
const tiktokToken = "https://open.tiktokapis.com/v2/oauth/token/";

export const providers: Record<ProviderId, Provider> = {
  google: {
    name: "Google",
    idLabel: "Client ID",
    console: "https://console.cloud.google.com/auth/clients",
    authorize: (app, redirect_uri, state, code_challenge) =>
      link("https://accounts.google.com/o/oauth2/v2/auth", {
        client_id: app.id,
        redirect_uri,
        state,
        code_challenge,
        code_challenge_method: "S256",
        response_type: "code",
        scope: GOOGLE_SCOPES.join(" "),
        access_type: "offline",
        prompt: "consent",
      }),
    exchange: async (app, redirect_uri, code, code_verifier) =>
      tokens(
        await callJson(
          "Google",
          googleToken,
          form({ client_id: app.id, client_secret: app.secret, redirect_uri, code, code_verifier, grant_type: "authorization_code" }),
        ),
      ),
    refresh: async (app, old) =>
      tokens(
        await callJson(
          "Google",
          googleToken,
          form({ client_id: app.id, client_secret: app.secret, refresh_token: old.refresh!, grant_type: "refresh_token" }),
        ),
        old,
      ),
    account: async (access) => {
      const me = await callJson("Google", "https://openidconnect.googleapis.com/v1/userinfo", bearer(access));
      return { user: me.sub, name: me.email };
    },
  },

  x: {
    name: "X",
    idLabel: "OAuth 2.0 Client ID",
    console: "https://console.x.com",
    authorize: (app, redirect_uri, state, code_challenge) =>
      link("https://x.com/i/oauth2/authorize", {
        client_id: app.id,
        redirect_uri,
        state,
        code_challenge,
        code_challenge_method: "S256",
        response_type: "code",
        scope: X_SCOPES.join(" "),
      }),
    exchange: async (app, redirect_uri, code, code_verifier) =>
      tokens(await callJson("X", xToken, form({ redirect_uri, code, code_verifier, grant_type: "authorization_code" }, xBasic(app)))),
    refresh: async (app, old) =>
      tokens(await callJson("X", xToken, form({ refresh_token: old.refresh!, grant_type: "refresh_token" }, xBasic(app))), old),
    account: async (access) => {
      const { data } = await callJson("X", "https://api.x.com/2/users/me", bearer(access));
      return { user: data.id, name: `@${data.username}` };
    },
  },

  instagram: {
    name: "Instagram",
    idLabel: "Instagram app ID",
    console: "https://developers.facebook.com/apps",
    authorize: (app, redirect_uri, state) =>
      link("https://www.instagram.com/oauth/authorize", {
        client_id: app.id,
        redirect_uri,
        state,
        response_type: "code",
        scope: "instagram_business_basic,instagram_business_content_publish",
      }),
    exchange: async (app, redirect_uri, code) => {
      const raw = await callJson(
        "Instagram",
        "https://api.instagram.com/oauth/access_token",
        form({ client_id: app.id, client_secret: app.secret, redirect_uri, code, grant_type: "authorization_code" }),
      );
      const short = raw.data?.[0] ?? raw; // Meta documents both shapes.
      return tokens(
        await callJson(
          "Instagram",
          link("https://graph.instagram.com/access_token", {
            grant_type: "ig_exchange_token",
            client_secret: app.secret,
            access_token: short.access_token,
          }),
        ),
      );
    },
    refresh: async (_app, old) =>
      tokens(
        await callJson(
          "Instagram",
          link("https://graph.instagram.com/refresh_access_token", { grant_type: "ig_refresh_token", access_token: old.access }),
        ),
        old,
      ),
    account: async (access) => {
      const me = await callJson("Instagram", "https://graph.instagram.com/me?fields=user_id,username", bearer(access));
      return { user: String(me.user_id), name: `@${me.username}` };
    },
  },

  tiktok: {
    name: "TikTok",
    idLabel: "Client key",
    console: "https://developers.tiktok.com/apps",
    authorize: (app, redirect_uri, state) =>
      link("https://www.tiktok.com/v2/auth/authorize/", {
        client_key: app.id,
        redirect_uri,
        state,
        response_type: "code",
        scope: "user.info.basic,video.upload",
      }),
    exchange: async (app, redirect_uri, code) =>
      tokens(
        await callJson(
          "TikTok",
          tiktokToken,
          form({ client_key: app.id, client_secret: app.secret, redirect_uri, code, grant_type: "authorization_code" }),
        ),
      ),
    refresh: async (app, old) =>
      tokens(
        await callJson(
          "TikTok",
          tiktokToken,
          form({ client_key: app.id, client_secret: app.secret, refresh_token: old.refresh!, grant_type: "refresh_token" }),
        ),
        old,
      ),
    account: async (access) => {
      const { data } = await callJson("TikTok", "https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name", bearer(access));
      return { user: data.user.open_id, name: data.user.display_name };
    },
  },
};

export function provider(id: string): Provider {
  if (!Object.hasOwn(providers, id)) throw new UserError(`Unknown account type: ${id}`);
  return providers[id as ProviderId];
}

export const challenge = async (verifier: string): Promise<string> => base64url(await sha256(verifier));

/** Instagram has no refresh token: a token renews itself, once it is a day old and before it expires. */
export function needsRefresh(id: ProviderId, token: Tokens, now = Date.now(), margin = 5 * 60_000): boolean {
  if (id === "instagram") return token.expires - now < 45 * 86_400_000 && now - token.obtained > 86_400_000;
  return token.expires - now < margin;
}
