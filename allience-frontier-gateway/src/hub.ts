import { DurableObject } from "cloudflare:workers";
import {
  address,
  baseOf,
  type CallArguments,
  discovery,
  fetchSpec,
  graphqlWrites,
  introspect,
  type Kind,
  openapi,
  type Operation,
  rank,
  safeHeaders,
} from "./catalog";
import * as gmail from "./gmail";
import { ApiError, base64url, call, type Env, jsonBody, page, random, readLimited, seal, sha256, sign, unseal, UserError } from "./lib";
import { type Authed, describe, driveCreate, driveRead, driveSearch, driveUpload, type Media, serve } from "./media";
import {
  type Account,
  type AppKeys,
  challenge,
  needsRefresh,
  provider,
  type ProviderId,
  providers,
  type Tokens,
} from "./providers";
import { notes, type Platform, problems, publish, type Target } from "./publish";
import { callTool, type Connection, finishSignIn, listTools, type McpSecret, SignIn } from "./upstream";

/** Services that work with a connected account. `spec` describes everything that their API can do. */
const BUILT_IN: Record<string, { account?: ProviderId; base: string; spec?: string }> = {
  gmail: { account: "google", base: "https://gmail.googleapis.com", spec: "https://gmail.googleapis.com/$discovery/rest?version=v1" },
  drive: { account: "google", base: "https://www.googleapis.com", spec: "https://www.googleapis.com/discovery/v1/apis/drive/v3/rest" },
  youtube: { account: "google", base: "https://www.googleapis.com", spec: "https://www.googleapis.com/discovery/v1/apis/youtube/v3/rest" },
  x: { account: "x", base: "https://api.x.com", spec: "https://api.x.com/2/openapi.json" },
  instagram: { account: "instagram", base: "https://graph.instagram.com" },
  tiktok: { account: "tiktok", base: "https://open.tiktokapis.com" },
  // The owner's frozen X archive. Public and read-only, so it needs no account and no key.
  xsnap: { base: "https://xsnap.app", spec: "https://xsnap.app/api/openapi.json" },
};

/**
 * Names under which command-line tools read a token. They are the variable names of the ytchan
 * pipeline (`media channels`), so that it runs unchanged. `user` hands out the account's id.
 */
const VARIABLES: Record<string, { account: ProviderId; user?: true }> = {
  YOUTUBE_ACCESS_TOKEN: { account: "google" },
  GOOGLE_ACCESS_TOKEN: { account: "google" },
  X_USER_ACCESS_TOKEN: { account: "x" },
  TIKTOK_ACCESS_TOKEN: { account: "tiktok" },
  // ytchan's Instagram client wants a Facebook Login token, which this is not: hence another name.
  INSTAGRAM_LOGIN_ACCESS_TOKEN: { account: "instagram" },
  INSTAGRAM_LOGIN_USER_ID: { account: "instagram", user: true },
};

/** A token handed to a tool is good for at least this long, enough for a large upload to start. */
const HANDOUT_MARGIN = 20 * 60_000;

const accountOf: Record<Platform, ProviderId> = { x: "x", instagram: "instagram", tiktok: "tiktok", youtube: "google" };

const DAY = 86_400_000;
const ANSWER_LIMIT = 60_000;

export type State = "waiting" | "sending" | "committing" | "posted" | "failed" | "unknown" | "cancelled";

export interface PostRequest {
  targets: Target[];
  media: string[];
  publish_at?: string;
  request_key?: string;
  /** Without it, everything is checked and described, and nothing is posted. */
  execute?: boolean;
}

export interface NewService {
  name: string;
  kind: Kind;
  url: string;
  base?: string;
  /** For example `Authorization: Bearer {key}`. */
  header?: string;
  key?: string;
}

type Row = Record<string, SqlStorageValue>;

/** Turns an expected error into data, because an error loses its class on the way out of a Durable Object. */
export type Result<T> = { ok: true; value: T } | { ok: false; error: string };

export class Hub extends DurableObject<Env> {
  private sql = this.ctx.storage.sql;
  private refreshing = new Map<ProviderId, Promise<string>>();
  private turns = new Map<string, Promise<void>>();

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.sql.exec(`
      CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS app (id TEXT PRIMARY KEY, sealed TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS account (id TEXT PRIMARY KEY, user TEXT NOT NULL, name TEXT NOT NULL, sealed TEXT NOT NULL, broken TEXT);
      CREATE TABLE IF NOT EXISTS pending (state TEXT PRIMARY KEY, target TEXT NOT NULL, verifier TEXT NOT NULL, expires INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS service (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, url TEXT NOT NULL, base TEXT NOT NULL, sealed TEXT NOT NULL, ready INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS operation (
        service TEXT NOT NULL, id TEXT NOT NULL, method TEXT NOT NULL, path TEXT NOT NULL, title TEXT NOT NULL,
        read INTEGER NOT NULL, schema TEXT NOT NULL, PRIMARY KEY (service, id));
      CREATE TABLE IF NOT EXISTS post (
        id TEXT PRIMARY KEY, request_key TEXT UNIQUE, created INTEGER NOT NULL, due INTEGER NOT NULL,
        media TEXT NOT NULL, origin TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS target (
        post TEXT NOT NULL, platform TEXT NOT NULL, options TEXT NOT NULL, state TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, result TEXT, finished INTEGER, PRIMARY KEY (post, platform));
      CREATE TABLE IF NOT EXISTS key (id TEXT PRIMARY KEY, name TEXT NOT NULL, hash TEXT NOT NULL, created INTEGER NOT NULL, used INTEGER);
    `);
  }

  /** The one entry point: runs a method and returns its result or its error as data. */
  async run<M extends Method>(method: M, ...args: Parameters<Hub[M]>): Promise<Result<Awaited<ReturnType<Hub[M]>>>> {
    try {
      return { ok: true, value: await (this[method] as any)(...args) };
    } catch (error) {
      if (!(error instanceof UserError)) console.error(method, error);
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  }

  // Accounts -------------------------------------------------------------------------------------

  accounts() {
    const accounts = new Map(this.rows("SELECT id, name, broken FROM account").map((row) => [row.id, row]));
    const apps = new Set(this.rows("SELECT id FROM app").map((row) => row.id));
    return (Object.keys(providers) as ProviderId[]).map((id) => ({
      id,
      service: providers[id].name,
      connected: accounts.has(id) && !accounts.get(id)!.broken,
      account: (accounts.get(id)?.name ?? null) as string | null,
      problem: (accounts.get(id)?.broken ?? null) as string | null,
      app: apps.has(id),
      id_label: providers[id].idLabel,
      console: providers[id].console,
    }));
  }

  async saveApp(id: string, keys: AppKeys) {
    provider(id);
    if (!keys.id?.trim() || !keys.secret?.trim()) throw new UserError("Both the ID and the secret are needed");
    const sealed = await this.seal(`app:${id}`, { id: keys.id.trim(), secret: keys.secret.trim() });
    this.sql.exec("INSERT OR REPLACE INTO app VALUES (?, ?)", id, sealed);
  }

  async startConnect(id: string, origin: string): Promise<string> {
    const app = await this.app(id as ProviderId);
    const verifier = random();
    const state = this.remember(id, verifier);
    return provider(id).authorize(app, `${origin}/connect/${id}/callback`, state, await challenge(verifier));
  }

  async finishConnect(id: string, origin: string, state: string, code: string): Promise<string> {
    const verifier = this.recall(state, id);
    const app = await this.app(id as ProviderId);
    const tokens = await provider(id).exchange(app, `${origin}/connect/${id}/callback`, code, verifier);
    const account: Account = await provider(id).account(tokens.access);
    const sealed = await this.seal(`account:${id}`, tokens);
    this.sql.exec("INSERT OR REPLACE INTO account VALUES (?, ?, ?, ?, NULL)", id, account.user, account.name, sealed);
    await this.schedule();
    for (const [service, { account: owner, spec }] of Object.entries(BUILT_IN)) {
      // The account works without the map; `refresh` builds it again.
      if (owner === id && spec) await this.map(service).catch((error) => console.error(service, error));
    }
    return account.name;
  }

  disconnect(id: string) {
    this.sql.exec("DELETE FROM account WHERE id = ?", id);
    for (const [service, { account }] of Object.entries(BUILT_IN)) {
      if (account === id) this.sql.exec("DELETE FROM operation WHERE service = ?", service);
    }
  }

  private async app(id: ProviderId): Promise<AppKeys> {
    provider(id);
    const row = this.row("SELECT sealed FROM app WHERE id = ?", id);
    if (!row) throw new UserError(`Enter the app keys for ${provider(id).name} first`);
    return unseal(this.env.SEAL_KEY, `app:${id}`, row.sealed as string);
  }

  private async token(id: ProviderId, force = false, margin?: number): Promise<string> {
    const running = this.refreshing.get(id);
    if (running) return running;
    const row = this.row("SELECT sealed, broken FROM account WHERE id = ?", id);
    if (!row) throw new UserError(`${provider(id).name} is not connected. Connect it in the panel.`);
    if (row.broken) throw new UserError(`${provider(id).name} has to be connected again in the panel: ${row.broken}`);
    const work = (async () => {
      const tokens = await unseal<Tokens>(this.env.SEAL_KEY, `account:${id}`, row.sealed as string);
      if (!force && !needsRefresh(id, tokens, Date.now(), margin)) return tokens.access;
      if (id !== "instagram" && !tokens.refresh) return tokens.access;
      try {
        const fresh = await provider(id).refresh(await this.app(id), tokens);
        this.sql.exec("UPDATE account SET sealed = ? WHERE id = ?", await this.seal(`account:${id}`, fresh), id);
        return fresh.access;
      } catch (error) {
        // An Instagram token that is less than a day old cannot be renewed, and is still good.
        if (id === "instagram" && tokens.expires > Date.now()) return tokens.access;
        if (error instanceof ApiError && [400, 401, 403].includes(error.status)) {
          this.sql.exec("UPDATE account SET broken = ? WHERE id = ?", error.message.slice(0, 300), id);
        }
        throw error;
      }
    })().finally(() => this.refreshing.delete(id));
    // X replaces its refresh token on every use, so there must never be two refreshes at once.
    this.refreshing.set(id, work);
    return work;
  }

  private authed(id: ProviderId): Authed {
    const send = async (url: string, init: RequestInit, timeout: number | undefined, force: boolean) => {
      const headers = new Headers(init.headers as HeadersInit);
      headers.set("authorization", `Bearer ${await this.token(id, force)}`);
      return call(provider(id).name, url, { ...init, headers }, timeout);
    };
    return async (url, init = {}, timeout) => {
      try {
        return await send(url, init, timeout, false);
      } catch (error) {
        // 401 means that nothing was done, so one more try with a new token is safe.
        if (error instanceof ApiError && error.status === 401) return send(url, init, timeout, true);
        throw error;
      }
    };
  }

  // Keys for command-line tools ------------------------------------------------------------------

  keys() {
    return this.rows("SELECT id, name, created, used FROM key ORDER BY created").map((k) => ({
      id: k.id as string,
      name: k.name as string,
      created: new Date(k.created as number).toISOString(),
      last_used: k.used ? new Date(k.used as number).toISOString() : null,
    }));
  }

  /** The key is shown once. Only its hash is kept. */
  async addKey(name: string) {
    const label = name.trim().slice(0, 60);
    if (!label) throw new UserError("Name the key after the tool or computer that will use it");
    const id = Buffer.from(crypto.getRandomValues(new Uint8Array(6))).toString("hex");
    const key = `afg_${id}_${random(32)}`;
    this.sql.exec("INSERT INTO key VALUES (?, ?, ?, ?, NULL)", id, label, base64url(await sha256(key)), Date.now());
    return { id, name: label, key };
  }

  removeKey(id: string) {
    this.sql.exec("DELETE FROM key WHERE id = ?", id);
  }

  private async holder(key: string): Promise<void> {
    const id = /^afg_([0-9a-f]{12})_[\w-]{43}$/.exec(key)?.[1];
    const row = id && this.row("SELECT hash FROM key WHERE id = ?", id);
    const hash = base64url(await sha256(key));
    // Compared as hashes of the same length, so the time taken says nothing about the key.
    if (!row || !crypto.subtle.timingSafeEqual(Buffer.from(hash), Buffer.from(row.hash as string))) throw new UserError("Unknown key");
    this.sql.exec("UPDATE key SET used = ? WHERE id = ?", Date.now(), id!);
  }

  /** Fresh tokens for a tool on the owner's computer, under the names the tool reads. */
  async tokens(key: string, names: string[]) {
    await this.holder(key);
    const wanted = names.length ? names : Object.keys(VARIABLES);
    const values: Record<string, string> = {};
    const missing: Record<string, string> = {};
    for (const name of wanted) {
      const variable = VARIABLES[name];
      if (!variable) {
        missing[name] = `Unknown name. Known: ${Object.keys(VARIABLES).join(", ")}`;
        continue;
      }
      try {
        const access = await this.token(variable.account, false, HANDOUT_MARGIN);
        values[name] = variable.user ? (this.row("SELECT user FROM account WHERE id = ?", variable.account)!.user as string) : access;
      } catch (error) {
        missing[name] = error instanceof Error ? error.message : String(error);
      }
    }
    return { values, missing };
  }

  /**
   * What was posted, one document per post, in the shape that `media ledger import` of the ytchan
   * pipeline reads: a platform, a permalink and the hash of the exact file.
   */
  async ledger(key: string) {
    await this.holder(key);
    const documents: object[] = [];
    for (const post of this.posts(undefined, 200)) {
      const platforms: Record<string, object> = {};
      for (const target of post.targets) {
        const file = post.files[0];
        if (target.state !== "posted" || !target.url || post.files.length !== 1 || !file?.sha256) continue;
        platforms[target.platform] = { status: "published", url: target.url, video: { sha256: file.sha256, bytes: file.size, name: file.name } };
      }
      if (Object.keys(platforms).length) documents.push({ kind: "afg-posts", schema_version: 1, post: post.id, published_at: post.publish_at, platforms });
    }
    return { documents };
  }

  // Posts ----------------------------------------------------------------------------------------

  async post(request: PostRequest, origin: string) {
    if (request.request_key) {
      const known = this.row("SELECT id FROM post WHERE request_key = ?", request.request_key);
      if (known) return { ...this.posts(known.id as string)[0]!, repeated: true };
    }
    if (request.targets.length === 0) throw new UserError("Choose at least one platform");
    const due = request.publish_at ? Date.parse(request.publish_at) : Date.now();
    if (Number.isNaN(due)) throw new UserError("publish_at has to be a time such as 2027-01-15T18:00:00-03:00");
    if (request.publish_at && due < Date.now() - 60_000) throw new UserError("publish_at is in the past");
    if (due > Date.now() + 365 * DAY) throw new UserError("publish_at is more than a year away");

    const google = this.authed("google");
    const media: Media[] = [];
    for (const ref of request.media) media.push(await describe(ref, google));
    const found = request.targets.flatMap((target) => problems(target, media));
    for (const { platform } of request.targets) {
      const account = this.accounts().find((a) => a.id === accountOf[platform])!;
      if (!account.connected) found.push(`${platform}: ${account.service} is not connected`);
    }
    if (found.length) throw new UserError(`Nothing was posted. ${found.join(". ")}.`);
    if (!request.execute) {
      return {
        dry_run: true,
        would_post: request.targets.map(({ platform, text, title, privacy, made_with_ai }) => ({ platform, text, title, privacy, made_with_ai })),
        publish_at: new Date(due).toISOString(),
        media: media.map(({ name, mime, size }) => ({ name, mime, size })),
        notes: request.targets.flatMap(notes),
        next: "Everything checks out and nothing was sent. Call again with execute: true to post.",
      };
    }

    const id = random(9);
    this.ctx.storage.transactionSync(() => {
      this.sql.exec(
        "INSERT INTO post VALUES (?, ?, ?, ?, ?, ?)",
        id,
        request.request_key ?? null,
        Date.now(),
        due,
        JSON.stringify(media),
        origin,
      );
      for (const target of request.targets) {
        this.sql.exec(
          "INSERT INTO target (post, platform, options, state) VALUES (?, ?, ?, 'waiting')",
          id,
          target.platform,
          JSON.stringify(target),
        );
      }
    });
    await this.schedule();
    return { ...this.posts(id)[0]!, notes: request.targets.flatMap(notes) };
  }

  posts(id?: string, limit = 30) {
    const posts = id
      ? this.rows("SELECT * FROM post WHERE id = ?", id)
      : this.rows("SELECT * FROM post ORDER BY due DESC LIMIT ?", limit);
    if (id && posts.length === 0) throw new UserError(`There is no post ${id}`);
    return posts.map((post) => ({
      id: post.id as string,
      publish_at: new Date(post.due as number).toISOString(),
      media: (JSON.parse(post.media as string) as Media[]).map((m) => m.name),
      files: (JSON.parse(post.media as string) as Media[]).map(({ name, size, sha256: hash }) => ({ name, size, sha256: hash })),
      targets: this.rows("SELECT * FROM target WHERE post = ? ORDER BY platform", post.id!).map((t) => {
        const { text, title } = JSON.parse(t.options as string) as Target;
        const state = (t.state === "committing" ? "sending" : t.state) as State;
        const result = (t.result ? JSON.parse(t.result as string) : {}) as { url?: string; id?: string; note?: string; error?: string };
        return { platform: t.platform as Platform, state, text, title, ...result };
      }),
    }));
  }

  async cancelPost(id: string) {
    const { rowsWritten } = this.sql.exec("UPDATE target SET state = 'cancelled', finished = ? WHERE post = ? AND state = 'waiting'", Date.now(), id);
    if (!rowsWritten) throw new UserError("Nothing to cancel: it is already sent, being sent, or does not exist");
    await this.schedule();
    return this.posts(id)[0]!;
  }

  /** Sends one target at a time, so that each has the full 15 minutes that an alarm may run. */
  override async alarm() {
    // Left over from a run that was cut off. After the commit nobody knows whether the post is out.
    this.sql.exec(
      "UPDATE target SET state = 'unknown', finished = ?, result = ? WHERE state = 'committing'",
      Date.now(),
      JSON.stringify({ error: "The gateway stopped while it was posting. Look at the account before you post again." }),
    );
    this.sql.exec(
      "UPDATE target SET state = 'failed', finished = ?, result = ? WHERE state = 'sending' AND attempts >= 2",
      Date.now(),
      JSON.stringify({ error: "Sending was cut off twice. The file may be too large." }),
    );
    const next = this.row(
      `SELECT t.*, p.media, p.origin FROM target t JOIN post p ON p.id = t.post
       WHERE t.state IN ('waiting', 'sending') AND p.due <= ? ORDER BY p.due, t.platform LIMIT 1`,
      Date.now(),
    );
    if (next) await this.send(next);
    else await this.upkeep();
    await this.schedule();
  }

  private async send(row: Row) {
    const target = JSON.parse(row.options as string) as Target;
    const media = JSON.parse(row.media as string) as Media[];
    const key = [row.post!, row.platform!];
    const account = accountOf[target.platform];
    let committed = false;
    const finish = (state: State, result: object) =>
      this.sql.exec(
        "UPDATE target SET state = ?, result = ?, finished = ? WHERE post = ? AND platform = ?",
        state,
        JSON.stringify(result),
        Date.now(),
        ...key,
      );
    this.sql.exec("UPDATE target SET state = 'sending', attempts = attempts + 1 WHERE post = ? AND platform = ?", ...key);
    try {
      const user = this.row("SELECT user FROM account WHERE id = ?", account)?.user as string;
      const result = await publish(
        {
          authed: this.authed(account),
          google: this.authed("google"),
          user,
          link: async (file) => `${row.origin}/media/${await sign(this.env.SEAL_KEY, "media", { ref: file.ref }, 3600)}`,
          commit: () => {
            committed = true;
            this.sql.exec("UPDATE target SET state = 'committing' WHERE post = ? AND platform = ?", ...key);
          },
        },
        target,
        media,
      );
      finish("posted", result);
    } catch (error) {
      const refused = error instanceof ApiError && error.status >= 400 && error.status < 500;
      const message = error instanceof Error ? error.message : String(error);
      if (committed && !refused) finish("unknown", { error: `${message}. It may be out: look at the account before you post again.` });
      else finish("failed", { error: message });
    }
  }

  private async upkeep() {
    this.sql.exec("DELETE FROM pending WHERE expires < ?", Date.now());
    this.sql.exec("DELETE FROM post WHERE due < ? AND id NOT IN (SELECT post FROM target WHERE state IN ('waiting', 'sending'))", Date.now() - 90 * DAY);
    this.sql.exec("DELETE FROM target WHERE post NOT IN (SELECT id FROM post)");
    // Instagram access ends for good when its token is not renewed for 60 days.
    if (this.row("SELECT 1 FROM account WHERE id = 'instagram' AND broken IS NULL")) {
      await this.token("instagram").catch((error) => console.error("instagram", error));
    }
  }

  private async schedule() {
    const due = this.row("SELECT min(p.due) AS due FROM target t JOIN post p ON p.id = t.post WHERE t.state IN ('waiting', 'sending')")?.due;
    await this.ctx.storage.setAlarm(Math.max(Date.now(), Math.min((due as number | null) ?? Infinity, Date.now() + DAY)));
  }

  async media(token: { ref: string }, request: Request): Promise<Response> {
    return serve(token.ref, this.authed("google"), request);
  }

  // Google ---------------------------------------------------------------------------------------

  gmailSearch = (query: string, cursor?: string) => gmail.gmailSearch(this.authed("google"), query, cursor);
  gmailThread = (id: string) => gmail.gmailThread(this.authed("google"), id);
  gmailWrite = (mail: gmail.Mail, send: boolean) => gmail.gmailWrite(this.authed("google"), mail, send);
  driveSearch = (query: string, cursor?: string) => driveSearch(this.authed("google"), query, cursor);
  driveCreate = (name: string, text: string, asDocument: boolean, folder?: string) =>
    driveCreate(this.authed("google"), name, text, asDocument, folder);
  driveUpload = (name: string, mime: string, size: number, folder?: string) =>
    driveUpload(this.authed("google"), name, mime, size, folder);
  async driveRead(ref: string, offset: number) {
    const { file, text } = await driveRead(this.authed("google"), ref);
    return text === null
      ? { ...file, note: `This is not text. To post it, use drive:${file.id} as media.` }
      : { ...file, ...page(text, offset, ANSWER_LIMIT) };
  }

  // Any other service ----------------------------------------------------------------------------

  services() {
    const counts = new Map(this.rows("SELECT service, count(*) AS n FROM operation GROUP BY service").map((r) => [r.service, r.n]));
    const connected = new Set(this.accounts().filter((a) => a.connected).map((a) => a.id));
    return [
      ...Object.entries(BUILT_IN)
        .filter(([, { account }]) => !account || connected.has(account))
        .map(([id, { base }]) => ({ id, kind: "openapi", address: base, ready: true, built_in: true, operations: Number(counts.get(id) ?? 0) })),
      ...this.rows("SELECT * FROM service ORDER BY id").map((s) => ({
        id: s.id as string,
        kind: s.kind as string,
        address: (s.base || s.url) as string,
        ready: s.ready === 1,
        built_in: false,
        operations: Number(counts.get(s.id!) ?? 0),
      })),
    ];
  }

  /** Reads an API description, so that the owner can see where a key would go before entering it. */
  async inspect(url: string) {
    const spec = await fetchSpec(https(url));
    return { base: baseOf(spec, url), operations: openapi(spec).length, title: String(spec.info?.title ?? "") };
  }

  async addService(service: NewService, origin: string): Promise<{ id: string; sign_in?: string }> {
    const id = service.name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    if (!id || id.length > 40) throw new UserError("Give the service a short name");
    if (Object.hasOwn(BUILT_IN, id)) throw new UserError(`${id} is built in. Choose another name.`);
    if (!["mcp", "openapi", "graphql"].includes(service.kind)) throw new UserError("Unknown kind of service");
    const url = service.url ? https(service.url) : "";
    const base = service.kind === "openapi" ? https(service.base ?? "") : "";
    if (service.kind !== "openapi" && !url) throw new UserError("The address is missing");

    const secret: McpSecret = service.key ? { headers: header(service.header, service.key) } : {};
    const sealed = await this.seal(`service:${id}`, secret);
    this.ctx.storage.transactionSync(() => {
      this.removeService(id);
      this.sql.exec("INSERT INTO service VALUES (?, ?, ?, ?, ?, 0)", id, service.kind, url, base, sealed);
    });
    this.sql.exec("INSERT OR REPLACE INTO meta VALUES ('origin', ?)", origin);
    return this.refreshService(id);
  }

  /** Connects and maps what the service can do. Returns an address when the owner has to sign in there. */
  async refreshService(id: string): Promise<{ id: string; sign_in?: string }> {
    try {
      await this.map(id);
      this.sql.exec("UPDATE service SET ready = 1 WHERE id = ?", id);
      if (Object.hasOwn(BUILT_IN, id) && !this.row("SELECT 1 FROM operation WHERE service = ?", id)) {
        throw new UserError(`${id} does not publish a description of its API yet. Paths still work, for example "GET /path".`);
      }
      return { id };
    } catch (error) {
      if (error instanceof SignIn) return { id, sign_in: error.url };
      throw error;
    }
  }

  async finishService(callback: string): Promise<string> {
    const params = new URLSearchParams(callback);
    const target = this.recall(params.get("state") ?? "").replace(/^service:/, "");
    await finishSignIn(await this.connection(target), params);
    await this.refreshService(target);
    return target;
  }

  removeService(id: string) {
    this.sql.exec("DELETE FROM service WHERE id = ?", id);
    this.sql.exec("DELETE FROM operation WHERE service = ?", id);
  }

  find(query: string, service?: string) {
    if (service) this.known(service);
    const rows = this.rows(
      `SELECT service, id, title, path, method, read FROM operation ${service ? "WHERE service = ?" : ""}`,
      ...(service ? [service] : []),
    ) as (Row & { id: string; title: string; path: string })[];
    return rank(rows, query, 8).map((op) => ({
      service: op.service,
      operation: op.id,
      does: op.title,
      request: ["tool", "query", "mutation"].includes(op.method as string) ? op.method : `${op.method} ${op.path}`,
      read_only: op.read === 1,
      arguments: JSON.parse(this.row("SELECT schema FROM operation WHERE service = ? AND id = ?", op.service!, op.id)!.schema as string),
    }));
  }

  async use(id: string, operation: string, args: Record<string, unknown>, mayWrite: boolean) {
    const service = this.known(id);
    const known = this.row("SELECT * FROM operation WHERE service = ? AND id = ?", id, operation);
    const refuse = () => {
      throw new UserError(`${operation} can change something. Use service_call for it.`);
    };
    if (service.kind === "mcp") {
      if (!known) throw new UserError(`${id} has no operation ${operation}. Look it up with service_find.`);
      if (!mayWrite && !known.read) refuse();
      return this.alone(id, async () => callTool(await this.connection(id), operation, args));
    }
    if (service.kind === "graphql") {
      if (typeof args.query !== "string") throw new UserError('GraphQL takes {"query": "…", "variables": {…}} as arguments');
      if (!mayWrite && graphqlWrites(args.query)) refuse();
      const { headers = {} } = await this.secret(id);
      return answer(await call(id, service.url, jsonBody({ query: args.query, variables: args.variables }, headers)));
    }

    const free = /^(GET|HEAD|POST|PUT|PATCH|DELETE) (\/\S*)$/.exec(operation);
    const method = (known?.method ?? free?.[1]) as string | undefined;
    const path = (known?.path ?? free?.[2]) as string | undefined;
    if (!method || !path) throw new UserError(`${id} has no operation ${operation}. Look it up with service_find, or use "GET /path".`);
    if (!mayWrite && !["GET", "HEAD"].includes(method)) refuse();
    const request = args as CallArguments;
    const url = address(service.base, path, request).href;
    const own = Object.hasOwn(BUILT_IN, id) ? {} : ((await this.secret(id)).headers ?? {});
    const headers: Record<string, string> = { accept: "application/json", ...safeHeaders(request.headers, own), ...own };
    const init: RequestInit = { method, headers };
    if (request.body !== undefined) {
      if (["GET", "HEAD"].includes(method)) throw new UserError(`${method} takes no body`);
      const text = typeof request.body === "string";
      if (!Object.keys(headers).some((h) => h.toLowerCase() === "content-type")) headers["content-type"] = text ? "text/plain" : "application/json";
      const encoded = headers["content-type"] === "application/x-www-form-urlencoded" && !text;
      init.body = text ? (request.body as string) : encoded ? new URLSearchParams(request.body as Record<string, string>).toString() : JSON.stringify(request.body);
    }
    return answer(await (service.account ? this.authed(service.account)(url, init) : call(id, url, init)));
  }

  private known(id: string): { kind: Kind; url: string; base: string; account?: ProviderId } {
    if (Object.hasOwn(BUILT_IN, id)) return { kind: "openapi", url: BUILT_IN[id]!.spec ?? "", ...BUILT_IN[id]! };
    const row = this.row("SELECT kind, url, base FROM service WHERE id = ?", id);
    if (!row) throw new UserError(`There is no service ${id}. Connected: ${this.services().map((s) => s.id).join(", ") || "none"}`);
    return row as { kind: Kind; url: string; base: string };
  }

  private async map(id: string) {
    const service = this.known(id);
    let operations: Operation[] = [];
    if (service.kind === "mcp") operations = await this.alone(id, async () => listTools(await this.connection(id)));
    else if (service.kind === "graphql") operations = await introspect(service.url, (await this.secret(id)).headers ?? {});
    else if (service.url) {
      // A built-in service that needs no account may not describe itself yet: then it has no operations.
      const quiet = Object.hasOwn(BUILT_IN, id) && !service.account;
      const spec = quiet ? await fetchSpec(service.url).catch(() => null) : await fetchSpec(service.url);
      operations = !spec ? [] : spec.discoveryVersion ? discovery(spec) : openapi(spec);
    }
    this.ctx.storage.transactionSync(() => {
      this.sql.exec("DELETE FROM operation WHERE service = ?", id);
      for (const op of operations) {
        this.sql.exec(
          "INSERT OR IGNORE INTO operation VALUES (?, ?, ?, ?, ?, ?, ?)",
          id,
          op.id,
          op.method,
          op.path,
          op.title,
          op.read ? 1 : 0,
          JSON.stringify(op.schema ?? null),
        );
      }
    });
  }

  /** One session with a server at a time: two could renew the same sign-in at once, and lose it. */
  private async alone<T>(id: string, work: () => Promise<T>): Promise<T> {
    const turn = (this.turns.get(id) ?? Promise.resolve()).then(work);
    const done = turn.then(() => {}, () => {});
    this.turns.set(id, done);
    return turn;
  }

  private secret(id: string): Promise<McpSecret> {
    return unseal(this.env.SEAL_KEY, `service:${id}`, this.row("SELECT sealed FROM service WHERE id = ?", id)!.sealed as string);
  }

  private async connection(id: string): Promise<Connection> {
    const row = this.row("SELECT url FROM service WHERE id = ?", id);
    if (!row) throw new UserError(`There is no service ${id}`);
    return {
      url: row.url as string,
      origin: this.row("SELECT value FROM meta WHERE key = 'origin'")!.value as string,
      state: () => this.remember(`service:${id}`, "-"),
      secret: await this.secret(id),
      save: async (secret) => {
        this.sql.exec("UPDATE service SET sealed = ? WHERE id = ?", await this.seal(`service:${id}`, secret), id);
      },
    };
  }

  // Helpers --------------------------------------------------------------------------------------

  private seal = (label: string, value: unknown) => seal(this.env.SEAL_KEY, label, value);
  private rows = (query: string, ...values: SqlStorageValue[]): Row[] => this.sql.exec<Row>(query, ...values).toArray();
  private row = (query: string, ...values: SqlStorageValue[]): Row | undefined => this.rows(query, ...values)[0];

  /** A sign-in that was started here. It is good once, for ten minutes. */
  private remember(target: string, verifier: string): string {
    const state = random();
    this.sql.exec("INSERT INTO pending VALUES (?, ?, ?, ?)", state, target, verifier, Date.now() + 600_000);
    return state;
  }

  private recall(state: string, target?: string): string {
    const row = this.row("DELETE FROM pending WHERE state = ? RETURNING *", state);
    const right = row && (row.expires as number) > Date.now() && (target ? row.target === target : String(row.target).startsWith("service:"));
    if (!right) throw new UserError("This sign-in has expired or was not started here. Connect again.");
    return (target ? row.verifier : row.target) as string;
  }
}

/** The methods that the Worker may call. */
export type Method =
  | "accounts" | "saveApp" | "startConnect" | "finishConnect" | "disconnect"
  | "post" | "posts" | "cancelPost" | "keys" | "addKey" | "removeKey" | "tokens" | "ledger"
  | "gmailSearch" | "gmailThread" | "gmailWrite" | "driveSearch" | "driveRead" | "driveCreate" | "driveUpload"
  | "services" | "inspect" | "addService" | "refreshService" | "finishService" | "removeService" | "find" | "use";

function https(url: string): string {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" && !parsed.username && !parsed.password) return parsed.href;
  } catch {}
  throw new UserError(url ? `An https address is needed, not ${url}` : "The address of the API is missing");
}

function header(template = "Authorization: Bearer {key}", key: string): Record<string, string> {
  const match = /^([\w-]+):\s*(.+)$/.exec(template.trim());
  if (!match || !/\{[^}]+\}/.test(match[2]!)) throw new UserError("Write the header like this: Authorization: Bearer {key}");
  if (/[\r\n]/.test(key)) throw new UserError("The key contains a line break");
  return { [match[1]!]: match[2]!.replace(/\{[^}]+\}/, () => key.trim()) };
}

async function answer(response: Response) {
  const type = response.headers.get("content-type") ?? "";
  if (type && !/json|text|xml|javascript|x-www-form/.test(type)) {
    await response.body?.cancel();
    return { status: response.status, note: `The answer is a file (${type}, ${response.headers.get("content-length") ?? "?"} bytes) and is not shown.` };
  }
  const bytes = await readLimited(response, 10_000_000);
  if (!bytes) throw new UserError("The answer is larger than 10 MB. Ask for less, for example with a limit.");
  const text = new TextDecoder().decode(bytes);
  if (text.length > ANSWER_LIMIT) {
    return { status: response.status, truncated: `Only the first ${ANSWER_LIMIT} of ${text.length} characters. Ask for less.`, body: text.slice(0, ANSWER_LIMIT) };
  }
  try {
    return { status: response.status, body: text ? JSON.parse(text) : null };
  } catch {
    return { status: response.status, body: text };
  }
}
