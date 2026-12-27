import type { Hub } from "./hub";

export interface Env {
  HUB: DurableObjectNamespace<Hub>;
  OAUTH_KV: KVNamespace;
  OWNER_PASSWORD: string;
  SEAL_KEY: string;
}

/** A message that is safe and useful to show to the owner or the agent. */
export class UserError extends Error {}

/** A service answered with an error. A 4xx means that it did not do what was asked. */
export class ApiError extends UserError {
  constructor(
    public service: string,
    public status: number,
    public body: string,
  ) {
    super(`${service} answered ${status}: ${body.slice(0, 600) || "(no details)"}`);
  }
}

const encoder = new TextEncoder();

export const base64url = (bytes: ArrayBuffer | Uint8Array): string =>
  Buffer.from(bytes instanceof ArrayBuffer ? new Uint8Array(bytes) : bytes).toString("base64url");

export const random = (bytes = 32): string => base64url(crypto.getRandomValues(new Uint8Array(bytes)));

export const sha256 = (text: string): Promise<ArrayBuffer> => crypto.subtle.digest("SHA-256", encoder.encode(text));

export async function sameSecret(a: string, b: string): Promise<boolean> {
  return crypto.subtle.timingSafeEqual(await sha256(a), await sha256(b));
}

async function derive(secret: string, purpose: string, algorithm: SubtleCryptoGenerateKeyAlgorithm, uses: string[]) {
  if (!secret || secret.length < 32) throw new UserError("SEAL_KEY is missing or shorter than 32 characters");
  const root = await crypto.subtle.importKey("raw", encoder.encode(secret), "HKDF", false, ["deriveKey"]);
  const params = { name: "HKDF", hash: "SHA-256", salt: new Uint8Array(), info: encoder.encode(purpose) };
  return crypto.subtle.deriveKey(params, root, algorithm, false, uses);
}

/** Encrypts a value for storage. `label` binds it to its place, so sealed values cannot be swapped. */
export async function seal(secret: string, label: string, value: unknown): Promise<string> {
  const key = await derive(secret, "afg seal", { name: "AES-GCM", length: 256 }, ["encrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = encoder.encode(JSON.stringify(value));
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: encoder.encode(label) }, key, data);
  return `${base64url(iv)}.${base64url(sealed)}`;
}

export async function unseal<T>(secret: string, label: string, sealed: string): Promise<T> {
  const key = await derive(secret, "afg seal", { name: "AES-GCM", length: 256 }, ["decrypt"]);
  const [iv = "", data = ""] = sealed.split(".");
  try {
    const plain = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: Buffer.from(iv, "base64url"), additionalData: encoder.encode(label) },
      key,
      Buffer.from(data, "base64url"),
    );
    return JSON.parse(new TextDecoder().decode(plain)) as T;
  } catch {
    throw new UserError("Stored credentials do not open with this SEAL_KEY. Restore the key, or connect the account again.");
  }
}

/** A signed, expiring token: `<payload>.<signature>`. `purpose` keeps one kind from passing as another. */
export async function sign(secret: string, purpose: string, value: object, seconds: number): Promise<string> {
  const payload = base64url(encoder.encode(JSON.stringify({ ...value, exp: Math.floor(Date.now() / 1000) + seconds })));
  const key = await derive(secret, `afg ${purpose}`, { name: "HMAC", hash: "SHA-256", length: 256 }, ["sign"]);
  return `${payload}.${base64url(await crypto.subtle.sign("HMAC", key, encoder.encode(payload)))}`;
}

export async function verify<T>(secret: string, purpose: string, token: string): Promise<T | null> {
  const [payload = "", signature = ""] = token.split(".");
  const key = await derive(secret, `afg ${purpose}`, { name: "HMAC", hash: "SHA-256", length: 256 }, ["verify"]);
  const good = await crypto.subtle.verify("HMAC", key, Buffer.from(signature, "base64url"), encoder.encode(payload));
  if (!good) return null;
  const value = JSON.parse(Buffer.from(payload, "base64url").toString()) as T & { exp: number };
  return value.exp > Date.now() / 1000 ? value : null;
}

/** Fetches and throws on an error status. Redirects are errors: following one could carry a credential elsewhere. */
export async function call(service: string, url: string, init: RequestInit = {}, timeout = 60_000): Promise<Response> {
  const response = await fetch(url, { redirect: "manual", signal: AbortSignal.timeout(timeout), ...init });
  if (response.status >= 300 && response.status !== 308) {
    const text = await response.text();
    throw new ApiError(service, response.status, text || (response.headers.get("location") ? "unexpected redirect" : ""));
  }
  return response;
}

export async function callJson<T = any>(service: string, url: string, init?: RequestInit, timeout?: number): Promise<T> {
  const text = await (await call(service, url, init, timeout)).text();
  try {
    return (text ? JSON.parse(text) : {}) as T;
  } catch {
    throw new UserError(`${service} did not answer with JSON`);
  }
}

export const jsonBody = (body: unknown, headers: Record<string, string> = {}): RequestInit => ({
  method: "POST",
  headers: { ...headers, "content-type": "application/json; charset=UTF-8" },
  body: JSON.stringify(body),
});

/** Reads a body up to `limit` bytes; null when it is longer. */
export async function readLimited(response: Response, limit: number): Promise<Uint8Array | null> {
  const chunks: Uint8Array[] = [];
  let size = 0;
  if (!response.body) return new Uint8Array();
  for await (const chunk of response.body as unknown as AsyncIterable<Uint8Array>) {
    size += chunk.byteLength;
    if (size > limit) return null;
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

export const sleep = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));

export function page(text: string, offset: number, length: number) {
  const end = offset + length;
  return end < text.length ? { text: text.slice(offset, end), next_offset: end, total: text.length } : { text: text.slice(offset) };
}
