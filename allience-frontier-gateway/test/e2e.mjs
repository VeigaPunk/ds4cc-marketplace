// End-to-end check against a gateway that is running locally (`npm run e2e` starts one).
// It signs in as the owner, walks the panel's actions, connects an agent through the full OAuth
// flow and calls a tool. It contacts no platform: every account stays unconnected.
import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";

const base = process.env.AFG_URL ?? "http://127.0.0.1:8799";
const password = process.env.AFG_PASSWORD ?? "local-owner-password-123456";
let cookie = "";
const steps = [];
const step = async (name, work) => {
  await work();
  steps.push(name);
  console.log(`ok  ${name}`);
};
const send = (path, init = {}) =>
  fetch(base + path, { redirect: "manual", ...init, headers: { ...(cookie ? { cookie } : {}), ...init.headers } });
const form = (fields, origin = base) => ({
  method: "POST",
  headers: { origin, "content-type": "application/x-www-form-urlencoded" },
  body: new URLSearchParams(fields).toString(),
});
const act = async (name, ...args) => {
  const response = await send(`/api/${name}`, { method: "POST", headers: { origin: base, "content-type": "application/json" }, body: JSON.stringify(args) });
  return { status: response.status, ...(await response.json()) };
};

await step("the panel asks a stranger to sign in", async () => {
  assert.equal((await send("/")).status, 401);
  assert.equal((await act("accounts")).status, 401);
});
await step("a form on another site cannot sign in", async () => {
  assert.equal((await send("/login", form({ password }, "https://evil.example"))).status, 403);
});
await step("a wrong password is refused and the right one signs in", async () => {
  assert.equal((await send("/login", form({ password: "wrong" }))).status, 403);
  const response = await send("/login", form({ password, next: "//evil.example" }));
  assert.equal(response.status, 303);
  assert.equal(response.headers.get("location"), "/");
  cookie = response.headers.get("set-cookie").split(";")[0];
  const panel = await send("/");
  assert.equal(panel.status, 200);
  assert.match(panel.headers.get("content-security-policy"), /script-src 'nonce-/);
  assert.match(await panel.text(), /Your gateway/);
});
await step("four accounts are listed and none is connected", async () => {
  const { value } = await act("accounts");
  assert.deepEqual(value.map((a) => a.id), ["google", "x", "instagram", "tiktok"]);
  assert.ok(value.every((a) => !a.connected));
});
await step("connecting starts at the platform with this gateway's redirect address", async () => {
  assert.equal((await send("/connect/x")).status, 400); // no app keys yet
  assert.equal((await act("saveApp", "x", { id: "client-id", secret: "client-secret" })).status, 200);
  const location = new URL((await send("/connect/x")).headers.get("location"));
  assert.equal(location.origin + location.pathname, "https://x.com/i/oauth2/authorize");
  assert.equal(location.searchParams.get("redirect_uri"), `${base}/connect/x/callback`);
  assert.equal(location.searchParams.get("code_challenge_method"), "S256");
  assert.equal((await send("/connect/x/callback?state=forged&code=abc")).status, 400);
});
await step("a post is refused while its account is not connected, and nothing is queued", async () => {
  const result = await act("post", { targets: [{ platform: "x", text: "hello" }], media: [], execute: true });
  assert.match(result.error, /Nothing was posted.*X is not connected/);
  assert.deepEqual((await act("posts")).value, []);
});
await step("the xsnap slot is listed as a built-in service", async () => {
  const { value } = await act("services");
  assert.ok(value.some((s) => s.id === "xsnap" && s.built_in && s.address === "https://xsnap.app"));
});
let key = "";
await step("a tool key fetches tokens over plain HTTPS, and only a valid key does", async () => {
  key = (await act("addKey", "e2e")).value.key;
  assert.match(key, /^afg_[0-9a-f]{12}_[\w-]{43}$/);
  assert.equal((await fetch(`${base}/v1/tokens`)).status, 401);
  assert.equal((await fetch(`${base}/v1/tokens`, { headers: { authorization: `Bearer ${key.slice(0, -1)}x` } })).status, 401);
  const response = await fetch(`${base}/v1/tokens?names=YOUTUBE_ACCESS_TOKEN,NOPE`, { headers: { authorization: `Bearer ${key}` } });
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
  const body = await response.json();
  assert.deepEqual(body.values, {});
  assert.match(body.missing.YOUTUBE_ACCESS_TOKEN, /Google is not connected/);
  assert.match(body.missing.NOPE, /Unknown name/);
  assert.deepEqual(await (await fetch(`${base}/v1/ledger`, { headers: { authorization: `Bearer ${key}` } })).json(), { documents: [] });
  const [{ id }] = (await act("keys")).value;
  await act("removeKey", id);
  assert.equal((await fetch(`${base}/v1/tokens`, { headers: { authorization: `Bearer ${key}` } })).status, 401);
});

let access = "";
await step("an agent connects through sign-in and consent", async () => {
  assert.equal((await fetch(`${base}/mcp`, { method: "POST", body: "{}" })).status, 401);
  const metadata = await (await fetch(`${base}/.well-known/oauth-authorization-server`)).json();
  assert.equal(metadata.token_endpoint, `${base}/token`);
  const redirect_uri = "https://agent.example/callback";
  const client = await (
    await fetch(metadata.registration_endpoint, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ client_name: "E2E agent", redirect_uris: [redirect_uri], token_endpoint_auth_method: "none" }),
    })
  ).json();
  const verifier = randomBytes(32).toString("base64url");
  const query = new URLSearchParams({
    response_type: "code",
    client_id: client.client_id,
    redirect_uri,
    scope: "gateway",
    state: "s1",
    code_challenge: createHash("sha256").update(verifier).digest("base64url"),
    code_challenge_method: "S256",
    resource: `${base}/mcp`,
  });
  const stranger = await fetch(`${base}/authorize?${query}`, { redirect: "manual" });
  assert.equal(stranger.status, 401); // consent needs the owner
  const consent = await send(`/authorize?${query}`);
  assert.equal(consent.status, 200);
  const page = await consent.text();
  assert.match(page, /E2E agent/);
  assert.match(page, /agent\.example/);
  const binding = consent.headers.getSetCookie().map((c) => c.split(";")[0]).join("; ");
  const handle = /name="handle" value="([^"]+)"/.exec(page)[1];
  const approved = await fetch(`${base}/authorize`, {
    ...form({ handle, decision: "approve" }),
    redirect: "manual",
    headers: { ...form({}).headers, cookie: `${cookie}; ${binding}` },
  });
  assert.equal(approved.status, 302);
  const back = new URL(approved.headers.get("location"));
  assert.equal(back.origin, "https://agent.example");
  assert.equal(back.searchParams.get("state"), "s1");
  const tokens = await (
    await fetch(metadata.token_endpoint, form({ grant_type: "authorization_code", code: back.searchParams.get("code"), client_id: client.client_id, redirect_uri, code_verifier: verifier, resource: `${base}/mcp` }))
  ).json();
  access = tokens.access_token;
  assert.ok(access && tokens.refresh_token);
});
await step("the agent lists the tools and reads the status", async () => {
  const rpc = async (method, params = {}) => {
    const response = await fetch(`${base}/mcp`, {
      method: "POST",
      headers: { authorization: `Bearer ${access}`, "content-type": "application/json", accept: "application/json, text/event-stream" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
    });
    assert.equal(response.status, 200, `${method}: ${response.status}`);
    const text = await response.text();
    return JSON.parse(text.startsWith("{") ? text : /^data: (.+)$/m.exec(text)[1]).result;
  };
  await rpc("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "e2e", version: "0" } });
  const names = (await rpc("tools/list")).tools.map((t) => t.name);
  for (const name of ["status", "post", "posts", "media_upload", "gmail_search", "gmail_send", "drive_read", "service_find", "service_read", "service_call", "integrations_search"]) {
    assert.ok(names.includes(name), `tool ${name}`);
  }
  const status = JSON.parse((await rpc("tools/call", { name: "status", arguments: {} })).content[0].text);
  assert.equal(status.accounts.length, 4);
  const refused = await rpc("tools/call", { name: "post", arguments: { text: "hi", x: {} } });
  assert.equal(refused.isError, true);
  assert.match(refused.content[0].text, /X is not connected/);
  const page = await rpc("tools/call", { name: "media_upload", arguments: { name: "page.html", mime: "text/html", size: 10 } });
  assert.equal(page.isError, true);
  assert.match(page.content[0].text, /Only images and videos/);
  const write = await rpc("tools/call", { name: "service_read", arguments: { service: "xsnap", operation: "POST /api/unpublish" } });
  assert.equal(write.isError, true);
  assert.match(write.content[0].text, /Use service_call/);
});
console.log(`\n${steps.length} steps passed`);
