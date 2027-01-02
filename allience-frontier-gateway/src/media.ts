import { ApiError, call, jsonBody, readLimited, UserError } from "./lib";

/** A file to post: `drive:<id>`, a Drive link, or an https URL. Nothing is copied into the gateway. */
export interface Media {
  ref: string;
  name: string;
  mime: string;
  size: number;
  /** Known for Drive files. It ties a post to the exact bytes, as the ytchan ledger does. */
  sha256?: string;
}

/** Fetches with the token of a connected account. */
export type Authed = (url: string, init?: RequestInit, timeout?: number) => Promise<Response>;

export function driveId(ref: string): string | null {
  if (ref.startsWith("drive:")) return ref.slice(6);
  if (!/^https:\/\/(drive|docs)\.google\.com\//.test(ref)) return null;
  const url = new URL(ref);
  return /\/d\/([\w-]+)/.exec(url.pathname)?.[1] ?? url.searchParams.get("id");
}

const driveFile = (id: string) => `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(id)}`;
const source = (ref: string) => ref.replace(/^drive:.*/, (r) => `${driveFile(r.slice(6))}?alt=media&supportsAllDrives=true`);

async function open(ref: string, google: Authed, headers: Record<string, string>): Promise<Response> {
  return ref.startsWith("drive:") ? google(source(ref), { headers }) : call("The media address", ref, { headers, redirect: "follow" });
}

export async function describe(ref: string, google: Authed): Promise<Media> {
  const id = driveId(ref);
  if (id) {
    const file: any = await (await google(`${driveFile(id)}?fields=id,name,mimeType,size,sha256Checksum&supportsAllDrives=true`)).json();
    if (!file.size) throw new UserError(`${file.name} is not a file that can be posted (${file.mimeType})`);
    return { ref: `drive:${file.id}`, name: file.name, mime: file.mimeType, size: Number(file.size), ...(file.sha256Checksum ? { sha256: file.sha256Checksum } : {}) };
  }
  if (!ref.startsWith("https://")) throw new UserError(`Media must be drive:<file id>, a Drive link or an https address: ${ref}`);
  const response = await open(ref, google, { range: "bytes=0-0" });
  await response.body?.cancel();
  const size = Number(response.headers.get("content-range")?.split("/")[1] ?? response.headers.get("content-length"));
  if (!size) throw new UserError(`The server of ${ref} does not say how large the file is. Put the file in Drive instead.`);
  const mime = (response.headers.get("content-type") ?? "").split(";")[0]!.trim().toLowerCase();
  return { ref, name: new URL(ref).pathname.split("/").pop() || "file", mime, size };
}

/** Bytes `start` to `end`, end not included. Large files are read piece by piece, never whole. */
export async function slice(media: Media, google: Authed, start: number, end: number): Promise<Uint8Array> {
  const response = await open(media.ref, google, { range: `bytes=${start}-${end - 1}` });
  const partial = response.status === 206;
  if (!partial && start > 0) {
    await response.body?.cancel();
    throw new UserError(`The server of ${media.name} cannot send a file in parts. Put the file in Drive instead.`);
  }
  const bytes = await readLimited(response, end - start);
  if (bytes?.byteLength !== end - start) throw new UserError(`${media.name} changed or was cut off while it was read`);
  return bytes;
}

/** Splits into pieces of `size`; the remainder joins the last piece (`merge`) or is a piece of its own. */
export function pieces(total: number, size: number, merge = false): [number, number][] {
  const count = merge ? Math.max(1, Math.floor(total / size)) : Math.ceil(total / size);
  return Array.from({ length: count }, (_, i) => [i * size, i === count - 1 ? total : (i + 1) * size]);
}

/** Serves a file to Instagram, which only takes media from a public address. */
export async function serve(ref: string, google: Authed, request: Request): Promise<Response> {
  const range = request.headers.get("range");
  try {
    const upstream = await open(ref, google, range ? { range } : {});
    const headers = new Headers({ "cache-control": "private, no-store", "x-content-type-options": "nosniff", "accept-ranges": "bytes" });
    for (const name of ["content-type", "content-length", "content-range"]) {
      const value = upstream.headers.get(name);
      if (value) headers.set(name, value);
    }
    if (request.method === "HEAD") await upstream.body?.cancel();
    return new Response(request.method === "HEAD" ? null : upstream.body, { status: upstream.status, headers });
  } catch (error) {
    return new Response(null, { status: error instanceof ApiError && error.status === 416 ? 416 : 502 });
  }
}

export async function driveSearch(google: Authed, query: string, page?: string) {
  const text = query.replace(/[\\']/g, "\\$&");
  const params = new URLSearchParams({
    q: `trashed = false${query ? ` and (name contains '${text}' or fullText contains '${text}')` : ""}`,
    fields: "nextPageToken,files(id,name,mimeType,size,modifiedTime,webViewLink)",
    pageSize: "25",
    supportsAllDrives: "true",
    includeItemsFromAllDrives: "true",
    ...(query ? {} : { orderBy: "modifiedTime desc" }), // Drive refuses an order together with fullText
    ...(page ? { pageToken: page } : {}),
  });
  return (await google(`https://www.googleapis.com/drive/v3/files?${params}`)).json<any>();
}

const EXPORTS: Record<string, string> = {
  "application/vnd.google-apps.document": "text/markdown",
  "application/vnd.google-apps.spreadsheet": "text/csv",
  "application/vnd.google-apps.presentation": "text/plain",
};

export async function driveRead(google: Authed, ref: string): Promise<{ file: any; text: string | null }> {
  const id = driveId(ref) ?? ref;
  const file: any = await (
    await google(`${driveFile(id)}?fields=id,name,mimeType,size,modifiedTime,webViewLink&supportsAllDrives=true`)
  ).json();
  const as = EXPORTS[file.mimeType];
  const readable = as || /^text\/|json|xml|yaml|javascript/.test(file.mimeType);
  if (!readable) return { file, text: null };
  const response = await google(
    as ? `${driveFile(id)}/export?mimeType=${encodeURIComponent(as)}` : `${driveFile(id)}?alt=media&supportsAllDrives=true`,
  );
  const bytes = await readLimited(response, 10_000_000);
  if (!bytes) throw new UserError(`${file.name} is larger than 10 MB of text`);
  return { file, text: new TextDecoder().decode(bytes) };
}

export async function driveCreate(google: Authed, name: string, text: string, asDocument: boolean, folder?: string) {
  const boundary = crypto.randomUUID();
  const metadata = {
    name,
    ...(folder ? { parents: [folder] } : {}),
    ...(asDocument ? { mimeType: "application/vnd.google-apps.document" } : {}),
  };
  const body = [
    `--${boundary}`,
    "content-type: application/json; charset=UTF-8",
    "",
    JSON.stringify(metadata),
    `--${boundary}`,
    `content-type: ${asDocument || name.endsWith(".md") ? "text/markdown" : "text/plain"}; charset=UTF-8`,
    "",
    text,
    `--${boundary}--`,
  ].join("\r\n");
  const url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&supportsAllDrives=true&fields=id,name,webViewLink";
  const init = { method: "POST", headers: { "content-type": `multipart/related; boundary=${boundary}` }, body };
  return (await google(url, init)).json<any>();
}

/**
 * Opens an upload into the owner's Drive for a file that is on the agent's computer. Google's answer
 * is an address that takes this one file and nothing else, so the bytes go straight to Drive and the
 * agent never holds a token.
 */
export async function driveUpload(google: Authed, name: string, mime: string, size: number, folder?: string) {
  if (!/^(image|video)\/[\w.+-]+$/.test(mime)) throw new UserError(`Only images and videos can be posted, not ${mime}`);
  const url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&supportsAllDrives=true&fields=id,name,mimeType,size";
  const response = await google(
    url,
    jsonBody({ name, mimeType: mime, ...(folder ? { parents: [folder] } : {}) }, { "x-upload-content-type": mime, "x-upload-content-length": String(size) }),
  );
  await response.body?.cancel();
  const address = response.headers.get("location");
  if (!address?.startsWith("https://www.googleapis.com/")) throw new UserError("Drive did not open an upload");
  return {
    upload_url: address,
    method: "PUT",
    headers: { "content-type": mime },
    next: "Send the file's bytes to upload_url, for example: curl -sS -T FILE -H 'content-type: TYPE' 'UPLOAD_URL'. The answer has the file's id: use drive:<id> as media in post. Whoever has this address can fill this one file, so do not write it into a file or a message.",
  };
}
