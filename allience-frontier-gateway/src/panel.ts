import type { OAuthHelpers } from "@cloudflare/workers-oauth-provider";

type Consent = Awaited<ReturnType<OAuthHelpers["describeConsent"]>>;

const escape = (text: unknown): string =>
  String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

/**
 * The look is a patch bay: every account and service is a socket on one rail, filled when a line
 * is plugged in. System fonts only, because the page loads nothing from anywhere else.
 */
const STYLE = `
:root{--fog:#eef2f4;--card:#fff;--ink:#16232b;--soft:#52646f;--line:#c9d3d9;--blue:#1f4fd8;--on:#1e7a4c;--warn:#a6470a;--bad:#b3261e;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root{--fog:#10181d;--card:#18232a;--ink:#e6edf0;--soft:#9db0ba;--line:#2e3d46;--blue:#8fb0ff;--on:#6fd3a0;--warn:#f0a868;--bad:#ff8a80}}
*{box-sizing:border-box}
html{font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fog);color:var(--ink)}
body{margin:0 auto;max-width:46rem;padding:2rem 1.25rem 5rem}
h1,h2{font-family:Charter,"Bitstream Charter","Sitka Text",Cambria,Georgia,serif;font-weight:600;line-height:1.15;margin:0}
h1{font-size:2.1rem;letter-spacing:-.01em}
h2{font-size:1.4rem;margin:3rem 0 .25rem}
p{margin:.4rem 0;max-width:38rem}
.soft{color:var(--soft)}
.small{font-size:.875rem}
a{color:var(--blue)}
code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.86em;overflow-wrap:anywhere}
.rail{list-style:none;margin:1rem 0 0;padding:0;border-left:2px solid var(--line)}
.rail>li{position:relative;padding:.1rem 0 1.15rem 1.4rem}
.rail>li::before{content:"";position:absolute;left:-.5rem;top:.3rem;width:.85rem;height:.85rem;border-radius:50%;background:var(--fog);border:2px solid var(--line)}
.rail>li.on::before{background:var(--on);border-color:var(--on)}
.rail>li.off::before{border-color:var(--warn)}
.rail>li.bad::before{background:var(--bad);border-color:var(--bad)}
.row{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:baseline}
.name{font-weight:600}
.grow{flex:1 1 12rem}
.box{background:var(--card);border:1px solid var(--line);border-radius:.6rem;padding:1rem;margin:.6rem 0}
label{display:block;font-size:.875rem;color:var(--soft);margin:.7rem 0 .2rem}
input,textarea,select{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:.4rem;padding:.5rem .6rem;width:100%}
input[type=checkbox]{width:auto;margin-right:.4rem}
textarea{min-height:5.5rem;resize:vertical}
button,.button{font:inherit;font-weight:600;cursor:pointer;border-radius:.4rem;padding:.5rem .9rem;border:1px solid var(--ink);background:var(--ink);color:var(--fog);text-decoration:none;display:inline-block}
button.plain,.button.plain{background:transparent;color:var(--ink);border-color:var(--line);font-weight:500}
button.link{background:none;border:0;padding:0;color:var(--blue);font-weight:500;text-decoration:underline}
button:disabled{opacity:.5;cursor:default}
:focus-visible{outline:3px solid var(--blue);outline-offset:2px}
.say{margin:.6rem 0;padding:.6rem .8rem;border-left:3px solid var(--blue);background:var(--card);white-space:pre-wrap;overflow-wrap:anywhere}
.say.bad{border-color:var(--bad)}
.say.good{border-color:var(--on)}
.checks{display:flex;flex-wrap:wrap;gap:.3rem 1.2rem;margin-top:.4rem}
.checks label{display:inline-flex;align-items:center;color:var(--ink);font-size:1rem;margin:0}
details summary{cursor:pointer;color:var(--blue)}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem}
[hidden]{display:none!important}
`;

const shell = (title: string, body: string, script = ""): string => `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>${escape(title)}</title><style>${STYLE}</style></head>
<body>${body}${script}</body></html>`;

export const messagePage = (message: string): string =>
  shell("Gateway", `<h1>Gateway</h1><p class="say bad">${escape(message)}</p><p><a href="/">Back to the panel</a></p>`);

export const loginPage = (next: string, wrong = false): string =>
  shell(
    "Sign in to your gateway",
    `<h1>Your gateway</h1>
<p class="soft">One address for your accounts and services. Only you can sign in.</p>
${wrong ? '<p class="say bad">That password is not right.</p>' : ""}
<form method="post" action="/login" class="box">
<input type="hidden" name="next" value="${escape(next)}">
<label for="password">Owner password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
<p><button>Sign in</button></p>
</form>`,
  );

export function consentPage(client: Consent, handle: string): string {
  const who = client.clientDomain
    ? `<strong>${escape(client.clientName)}</strong>, verified as <strong>${escape(client.clientDomain)}</strong>`
    : `an app that calls itself <strong>${escape(client.clientName)}</strong> (the name is its own claim)`;
  return shell(
    "Connect an app to your gateway",
    `<h1>Connect an app</h1>
<p>${who} asks to use your gateway.</p>
<div class="box">
<p>It will be able to use every connected account and service: read and send mail, read and create Drive files, post to your social accounts, and call the services you added.</p>
<p>After you allow it, you are sent to <strong class="mono">${escape(client.redirectHost)}</strong>.</p>
${client.redirectIsLoopback ? '<p class="say bad">That address is on this computer. Any program running here could be listening on it. Allow only if you started this yourself.</p>' : ""}
</div>
<form method="post" action="/authorize" class="row">
<input type="hidden" name="handle" value="${escape(handle)}">
<button name="decision" value="approve">Allow</button>
<button name="decision" value="deny" class="plain">Refuse</button>
</form>`,
  );
}

/** The panel builds itself in the browser from the same actions that the agent tools use. */
export const panelPage = (nonce: string, origin: string): string =>
  shell(
    "Your gateway",
    `<header><div><h1>Your gateway</h1><p class="soft">Accounts and services, connected directly with your own keys.</p></div>
<form method="post" action="/logout"><button class="plain">Sign out</button></form></header>
<div id="say" role="status" aria-live="polite"></div>

<h2 id="agent">Connect an agent</h2>
<p>Add this address as a custom connector or MCP server in Claude or any other agent. It asks you to sign in here once.</p>
<p class="box mono" id="address">${escape(origin)}/mcp</p>

<h2 id="accounts">Accounts</h2>
<p class="soft">Each one uses a developer app that you own, so no company sits in between.</p>
<ul class="rail" id="account-list"></ul>

<h2 id="post">Post</h2>
<form id="post-form" class="box">
<label for="post-text">Text</label><textarea id="post-text"></textarea>
<label for="post-media">Media, one per line: a Drive link, <span class="mono">drive:&lt;file id&gt;</span> or an https address</label>
<textarea id="post-media" style="min-height:3.2rem"></textarea>
<label for="post-ai">Is the media AI-made and realistic? The platforms ask.</label>
<select id="post-ai"><option value="">Choose when there is media</option><option value="false">No</option><option value="true">Yes, label it</option></select>
<div class="checks" id="post-platforms">
<label><input type="checkbox" value="x">X</label><label><input type="checkbox" value="instagram">Instagram</label>
<label><input type="checkbox" value="tiktok">TikTok draft</label><label><input type="checkbox" value="youtube">YouTube</label></div>
<div id="post-youtube" hidden>
<label for="post-title">YouTube title</label><input id="post-title" maxlength="100">
<label for="post-privacy">YouTube privacy</label>
<select id="post-privacy"><option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select></div>
<label for="post-when">When. Leave empty to post now.</label><input id="post-when" type="datetime-local">
<p class="row"><button type="button" id="post-check" class="plain">Check</button><button type="submit">Post</button></p>
</form>
<ul class="rail" id="post-list"></ul>

<h2 id="services">Services</h2>
<p class="soft">Everything a service's own API or MCP server offers, not a selection.</p>
<ul class="rail" id="service-list"></ul>

<h2 id="add">Add a service</h2>
<form id="search-form" class="row"><input class="grow" id="search" placeholder="Search integrations.sh, for example: linear" aria-label="Search integrations.sh">
<button class="plain">Search</button></form>
<ul class="rail" id="search-list"></ul>
<form id="add-form" class="box">
<label for="add-name">Name</label><input id="add-name" required maxlength="40">
<label for="add-kind">Kind</label><select id="add-kind"><option value="mcp">MCP server</option><option value="openapi">API with an OpenAPI description</option><option value="graphql">GraphQL API</option></select>
<label for="add-url">Address of the server, the description or the GraphQL endpoint</label><input id="add-url" type="url" placeholder="https://">
<div id="add-base-row" hidden><label for="add-base">Address that the API's paths start from</label><input id="add-base" type="url" placeholder="https://api.example.com">
<p class="small"><button type="button" class="link" id="add-inspect">Read it from the description</button></p></div>
<label for="add-header">Header for the key, if it needs one</label><input id="add-header" value="Authorization: Bearer {key}">
<label for="add-key">Key. Leave empty when the service has you sign in, or needs none.</label><input id="add-key" type="password" autocomplete="off">
<p><button>Add service</button></p>
</form>

<h2 id="keys">Keys for tools on your computer</h2>
<p class="soft">A command-line tool, such as the ytchan pipeline, uses a key to fetch fresh tokens for your accounts. No MCP is involved.</p>
<ul class="rail" id="key-list"></ul>
<form id="key-form" class="row"><input class="grow" id="key-name" placeholder="Name it after the tool or computer" aria-label="Key name" required maxlength="60">
<button class="plain">Create key</button></form>
<div id="key-new"></div>`,
    `<script nonce="${nonce}">${SCRIPT}</script>`,
  );

const SCRIPT = String.raw`
const $ = (id) => document.getElementById(id);
const h = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid);
  return el;
};
const say = (text, kind = "") => { $("say").replaceChildren(text ? h("p", { className: "say " + kind, textContent: text }) : ""); if (text) $("say").scrollIntoView({ block: "nearest" }); };
async function act(name, ...args) {
  const response = await fetch("/api/" + name, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(args) });
  if (response.status === 401) { location.reload(); throw new Error("Sign in again"); }
  const data = await response.json();
  if (data.error) throw new Error(data.error);
  return data.value;
}
const guard = (work) => async (event) => {
  event?.preventDefault?.();
  try { say(""); await work(event); } catch (error) { say(error.message, "bad"); }
};
const button = (text, work, className = "plain") => h("button", { type: "button", className, textContent: text, onclick: guard(work) });

async function accounts() {
  const list = await act("accounts");
  $("account-list").replaceChildren(...list.map((a) => {
    const redirect = location.origin + "/connect/" + a.id + "/callback";
    const id = h("input", { autocomplete: "off", ariaLabel: a.id_label });
    const secret = h("input", { type: "password", autocomplete: "off", ariaLabel: "Secret" });
    const keys = h("details", { open: !a.app },
      h("summary", { textContent: a.app ? "Replace the app keys" : "Enter the app keys" }),
      h("p", { className: "small soft" }, "Create an app in ", h("a", { href: a.console, target: "_blank", rel: "noreferrer", textContent: "the developer console" }), " and give it this redirect address:"),
      h("p", { className: "mono small", textContent: redirect }),
      h("label", { textContent: a.id_label }), id, h("label", { textContent: "Secret" }), secret,
      h("p", {}, button("Save keys", async () => { await act("saveApp", a.id, { id: id.value, secret: secret.value }); say("Keys saved. Now connect.", "good"); await accounts(); }, "")));
    return h("li", { className: a.connected ? "on" : a.problem ? "bad" : "off" },
      h("div", { className: "row" },
        h("span", { className: "name grow", textContent: a.service }),
        h("span", { className: "soft", textContent: a.connected ? a.account : a.problem ? "Needs to be connected again" : a.app ? "Not connected" : "No app keys yet" }),
        a.app && h("a", { className: "button" + (a.connected ? " plain" : ""), href: "/connect/" + a.id, textContent: a.connected ? "Connect again" : "Connect" }),
        (a.connected || a.problem) && button("Disconnect", async () => { await act("disconnect", a.id); await refresh(); })),
      a.problem && h("p", { className: "small soft", textContent: a.problem }),
      keys);
  }));
}

function draft(execute) {
  const chosen = [...$("post-platforms").querySelectorAll("input:checked")].map((box) => box.value);
  const ai = $("post-ai").value;
  const targets = chosen.map((platform) => ({
    platform, text: $("post-text").value, ...(ai ? { made_with_ai: ai === "true" } : {}),
    ...(platform === "youtube" ? { title: $("post-title").value, privacy: $("post-privacy").value } : {}),
  }));
  const when = $("post-when").value;
  return { targets, media: $("post-media").value.split("\n").map((line) => line.trim()).filter(Boolean), execute,
    ...(when ? { publish_at: new Date(when).toISOString() } : {}) };
}
async function posts() {
  const list = await act("posts");
  $("post-list").replaceChildren(...list.map((post) => h("li", { className: post.targets.every((t) => t.state === "posted") ? "on" : post.targets.some((t) => ["failed", "unknown"].includes(t.state)) ? "bad" : "off" },
    h("div", { className: "row" },
      h("span", { className: "name grow", textContent: new Date(post.publish_at).toLocaleString() }),
      post.targets.some((t) => t.state === "waiting") && button("Cancel", async () => { await act("cancelPost", post.id); await posts(); })),
    ...post.targets.map((t) => h("p", { className: "small" },
      h("strong", { textContent: t.platform + ": " + t.state + " " }),
      t.url ? h("a", { href: t.url, target: "_blank", rel: "noreferrer", textContent: t.url }) : (t.error || t.note || (t.title || t.text || "").slice(0, 90)))))));
}

async function services() {
  const list = await act("services");
  $("service-list").replaceChildren(...list.map((s) => h("li", { className: s.ready && s.operations ? "on" : "off" },
    h("div", { className: "row" },
      h("span", { className: "name", textContent: s.id }),
      h("span", { className: "soft grow small", textContent: s.operations + " operations, " + (s.kind === "mcp" ? "MCP" : s.kind === "graphql" ? "GraphQL" : "API") + ", " + s.address }),
      button("Read again", async () => { const r = await act("refreshService", s.id); if (r.sign_in) location.href = r.sign_in; else { say(s.id + " is up to date.", "good"); await services(); } }),
      !s.built_in && button("Remove", async () => { await act("removeService", s.id); await services(); })))));
}

function fill(domain, surface) {
  $("add-name").value = domain.split(".")[0];
  $("add-kind").value = surface.kind;
  $("add-url").value = surface.url || "";
  $("add-header").value = surface.auth?.header ? surface.auth.header + ": {key}" : "Authorization: Bearer {key}";
  kind();
  $("add-form").scrollIntoView({ behavior: "smooth" });
  $("add-key").focus();
}
const kind = () => { $("add-base-row").hidden = $("add-kind").value !== "openapi"; };

async function keys() {
  const list = await act("keys");
  $("key-list").replaceChildren(...list.map((k) => h("li", { className: "on" }, h("div", { className: "row" },
    h("span", { className: "name", textContent: k.name }),
    h("span", { className: "soft grow small", textContent: k.last_used ? "Last used " + new Date(k.last_used).toLocaleString() : "Never used" }),
    button("Delete", async () => { await act("removeKey", k.id); await keys(); })))));
}

const refresh = () => Promise.all([accounts(), posts(), services(), keys()]);

$("post-platforms").addEventListener("change", () => { $("post-youtube").hidden = !$("post-platforms").querySelector("[value=youtube]").checked; });
$("post-check").onclick = guard(async () => {
  const plan = await act("post", draft(false));
  say(["Ready. Nothing was sent.", ...plan.would_post.map((t) => t.platform + ": " + (t.title || t.text || "(media only)").slice(0, 120)), ...plan.notes].join("\n"), "good");
});
$("post-form").onsubmit = guard(async () => {
  const result = await act("post", draft(true));
  say(["Queued.", ...(result.notes || [])].join("\n"), "good");
  await posts();
});
$("search-form").onsubmit = guard(async () => {
  const found = await act("integrations", $("search").value);
  $("search-list").replaceChildren(...(found.length ? found : [{ domain: "Nothing found", surfaces: [] }]).map((r) => h("li", {},
    h("div", { className: "name", textContent: r.domain }), r.description && h("p", { className: "small soft", textContent: r.description }),
    h("p", { className: "row small" }, ...r.surfaces.filter((s) => ["mcp", "openapi", "graphql"].includes(s.kind)).map((s) =>
      button("Use its " + (s.kind === "mcp" ? "MCP server" : s.kind === "graphql" ? "GraphQL API" : "API"), () => fill(r.domain, s)))))));
});
$("add-kind").onchange = kind;
$("add-inspect").onclick = guard(async () => {
  const found = await act("inspect", $("add-url").value);
  $("add-base").value = found.base || "";
  say((found.title || "The description") + " lists " + found.operations + " operations.", "good");
});
$("add-form").onsubmit = guard(async () => {
  const result = await act("addService", { name: $("add-name").value, kind: $("add-kind").value, url: $("add-url").value,
    base: $("add-base").value, header: $("add-header").value, key: $("add-key").value });
  if (result.sign_in) { location.href = result.sign_in; return; }
  $("add-form").reset(); kind();
  say(result.id + " is connected.", "good");
  await services();
});
$("key-form").onsubmit = guard(async () => {
  const made = await act("addKey", $("key-name").value);
  $("key-form").reset();
  $("key-new").replaceChildren(h("div", { className: "box" },
    h("p", {}, h("strong", { textContent: "Copy this key now. It is not shown again." })),
    h("p", { className: "mono", textContent: made.key }),
    h("p", { className: "small soft", textContent: "On your computer, save it for the afg-token helper:" }),
    h("p", { className: "mono small", textContent: "afg-token --save " + location.origin })));
  await keys();
});
guard(refresh)();
`;
