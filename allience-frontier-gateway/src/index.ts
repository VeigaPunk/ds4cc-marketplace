import { AuthorizationError, CimdFetchError, type OAuthHelpers, OAuthProvider } from "@cloudflare/workers-oauth-provider";
import { integrationsSearch } from "./catalog";
import { type Env, sameSecret, sign, verify } from "./lib";
import { hub, mcp } from "./mcp";
import { consentPage, loginPage, messagePage, panelPage } from "./panel";
import { clientMetadata } from "./upstream";

export { Hub } from "./hub";

type Bound = Env & { OAUTH_PROVIDER: OAuthHelpers };

const COOKIE = "__Host-afg";
const MONTH = 30 * 86_400;

function html(body: string, status = 200, headers = new Headers(), nonce = ""): Response {
  headers.set("content-type", "text/html; charset=utf-8");
  headers.set("cache-control", "no-store");
  headers.set("x-content-type-options", "nosniff");
  headers.set("x-frame-options", "DENY");
  headers.set("referrer-policy", "same-origin");
  headers.set(
    "content-security-policy",
    `default-src 'none'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'${nonce ? `; script-src 'nonce-${nonce}'` : ""}`,
  );
  return new Response(body, { status, headers });
}

const redirect = (location: string, headers = new Headers()) => {
  headers.set("location", location);
  return new Response(null, { status: 303, headers });
};

async function signedIn(request: Request, env: Env): Promise<boolean> {
  const token = new RegExp(`(?:^|; )${COOKIE}=([^;]+)`).exec(request.headers.get("cookie") ?? "")?.[1];
  if (!token) return false;
  const session = await verify<{ owner: string }>(env.SEAL_KEY, "session", token).catch(() => null);
  // A new password ends every session.
  return !!session && sameSecret(session.owner, await fingerprint(env));
}

const fingerprint = async (env: Env) => Buffer.from(await crypto.subtle.digest("SHA-256", Buffer.from(`afg ${env.OWNER_PASSWORD}`))).toString("hex");

async function login(request: Request, env: Env): Promise<Response> {
  const form = await request.formData();
  const next = String(form.get("next") ?? "/");
  // Only a path on this host: "//evil.example" and "/\evil.example" would leave it.
  const target = /^\/(?![/\\])/.test(next) ? next : "/";
  if ((env.OWNER_PASSWORD ?? "").length < 20) return html(messagePage("Set OWNER_PASSWORD to at least 20 characters first."), 500);
  if (!(await sameSecret(String(form.get("password") ?? ""), env.OWNER_PASSWORD))) return html(loginPage(target, true), 403);
  const token = await sign(env.SEAL_KEY, "session", { owner: await fingerprint(env) }, MONTH);
  return redirect(target, new Headers({ "set-cookie": `${COOKIE}=${token}; Path=/; Max-Age=${MONTH}; HttpOnly; Secure; SameSite=Lax` }));
}

async function authorize(request: Request, env: Bound): Promise<Response> {
  const oauth = env.OAUTH_PROVIDER;
  try {
    if (request.method !== "POST") {
      const wanted = await oauth.parseAuthRequest(request);
      const details = await oauth.describeConsent(wanted);
      const consent = await oauth.beginConsent(wanted);
      const headers = new Headers(consent.headers);
      headers.set("content-type", "text/html; charset=utf-8");
      return new Response(consentPage(details, consent.handle), { headers });
    }
    const form = await request.formData();
    const handle = String(form.get("handle"));
    if (form.get("decision") !== "approve") {
      const denied = await oauth.denyConsent(request, handle);
      return new Response(null, { status: 302, headers: denied.headers });
    }
    const approved = await oauth.approveConsent(request, handle);
    const { redirectTo } = await oauth.completeAuthorization({
      request: approved.request,
      userId: "owner",
      metadata: {},
      scope: approved.request.scope,
      props: {},
    });
    approved.headers.set("location", redirectTo);
    return new Response(null, { status: 302, headers: approved.headers });
  } catch (error) {
    if (error instanceof AuthorizationError && error.redirectTo) return Response.redirect(error.redirectTo, 302);
    if (error instanceof AuthorizationError) return html(messagePage(error.description), 400);
    if (error instanceof CimdFetchError) return html(messagePage("This app could not be verified."), 400);
    throw error;
  }
}

/** What the panel can do. The body is the list of arguments. */
const ACTIONS = [
  "accounts", "saveApp", "disconnect", "post", "posts", "cancelPost", "driveSearch",
  "services", "inspect", "addService", "refreshService", "removeService", "keys", "addKey", "removeKey",
] as const;

async function api(name: string, request: Request, env: Env, origin: string): Promise<Response> {
  const args = (await request.json()) as any[];
  try {
    const run = hub(env) as (method: string, ...args: unknown[]) => Promise<unknown>;
    if (name === "integrations") return Response.json({ value: await integrationsSearch(String(args[0])) });
    if (!(ACTIONS as readonly string[]).includes(name)) return Response.json({ error: "Unknown action" }, { status: 404 });
    const withOrigin = name === "post" || name === "addService" ? [args[0], origin] : args;
    return Response.json({ value: (await run(name, ...withOrigin)) ?? null });
  } catch (error) {
    return Response.json({ error: error instanceof Error ? error.message : String(error) }, { status: 400 });
  }
}

/**
 * For command-line tools on the owner's computer, which hold a key from the panel. Plain HTTPS and
 * JSON, because tools such as the ytchan pipeline take a token from their environment and speak no MCP.
 */
async function tools(path: string, request: Request, env: Env): Promise<Response> {
  const headers = { "cache-control": "no-store" };
  const key = /^Bearer (afg_[\w-]+)$/.exec(request.headers.get("authorization") ?? "")?.[1];
  if (!key) return Response.json({ error: "Send the key as: Authorization: Bearer afg_…" }, { status: 401, headers });
  const run = hub(env);
  try {
    if (path === "/v1/tokens") {
      const names = (new URL(request.url).searchParams.get("names") ?? "").split(",").filter(Boolean);
      return Response.json(await run("tokens", key, names), { headers });
    }
    if (path === "/v1/ledger") return Response.json(await run("ledger", key), { headers });
    return Response.json({ error: "There is nothing here" }, { status: 404, headers });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    return Response.json({ error: message }, { status: message === "Unknown key" ? 401 : 400, headers });
  }
}

async function site(request: Request, env: Bound): Promise<Response> {
  const url = new URL(request.url);
  const { pathname: path, origin } = url;
  const read = request.method === "GET" || request.method === "HEAD";

  if (path === "/client.json" && read) return Response.json({ client_id: `${origin}/client.json`, ...clientMetadata(origin) });
  if (path.startsWith("/media/") && read) {
    const token = await verify<{ ref: string }>(env.SEAL_KEY, "media", path.slice(7)).catch(() => null);
    return token ? (env.HUB.getByName("owner") as any).media(token, request) : new Response(null, { status: 404 });
  }

  if (path.startsWith("/v1/")) return read ? tools(path, request, env) : new Response(null, { status: 405 });

  // Everything below acts for the owner. A form or script on another site must not.
  if (!read && request.headers.get("origin") !== origin) return html(messagePage("This request came from another site."), 403);
  if (path === "/login" && request.method === "POST") return login(request, env);
  if (!(await signedIn(request, env))) {
    if (path.startsWith("/api/")) return Response.json({ error: "Sign in again" }, { status: 401 });
    return html(loginPage(read ? `${path}${url.search}` : "/"), 401);
  }

  if (path === "/authorize") return authorize(request, env);
  if (path.startsWith("/api/") && request.method === "POST") return api(path.slice(5), request, env, origin);
  if (path === "/logout" && request.method === "POST") {
    return redirect("/", new Headers({ "set-cookie": `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` }));
  }
  if (!read) return new Response(null, { status: 405 });

  const run = hub(env);
  const connect = /^\/connect\/(\w+)(\/callback)?$/.exec(path);
  try {
    if (path === "/connect/callback") {
      const refused = url.searchParams.get("error");
      if (refused) throw new Error(`The service answered: ${refused}`);
      await run("finishService", url.searchParams.toString());
      return redirect("/#services");
    }
    if (connect?.[2]) {
      const code = url.searchParams.get("code");
      if (!code) throw new Error(url.searchParams.get("error_description") ?? url.searchParams.get("error") ?? "No code came back");
      await run("finishConnect", connect[1]!, origin, url.searchParams.get("state") ?? "", code);
      return redirect("/#accounts");
    }
    if (connect) return redirect(await run("startConnect", connect[1]!, origin));
  } catch (error) {
    return html(messagePage(error instanceof Error ? error.message : String(error)), 400);
  }
  if (path !== "/") return html(messagePage("There is nothing here."), 404);
  const nonce = crypto.randomUUID();
  return html(panelPage(nonce, origin), 200, new Headers(), nonce);
}

const servers = new Map<string, OAuthProvider<Env>>();

/** The addresses in the sign-in metadata follow the host that the gateway runs on. */
function server(origin: string): OAuthProvider<Env> {
  let found = servers.get(origin);
  if (!found) {
    found = new OAuthProvider<Env>({
      apiRoute: "/mcp",
      apiHandler: { fetch: (request, env) => mcp(request as Request, env as Env) },
      defaultHandler: { fetch: (request, env) => site(request as Request, env as Bound) },
      authorizeEndpoint: "/authorize",
      tokenEndpoint: "/token",
      clientRegistrationEndpoint: "/register",
      clientIdMetadataDocumentEnabled: true,
      scopesSupported: ["gateway", "offline_access"],
      requiredScopes: ["gateway"],
      resourceMetadata: { resource: `${origin}/mcp`, authorization_servers: [origin], resource_name: "Allience Frontier Gateway" },
      refreshTokenIdleTTL: 90 * 86_400,
    });
    servers.set(origin, found);
  }
  return found;
}

export default {
  // The library keeps its helpers on env. A copy per request keeps one address's helpers from answering for another.
  fetch: (request, env, ctx) => server(new URL(request.url).origin).fetch(request, { ...env }, ctx),
} satisfies ExportedHandler<Env>;
