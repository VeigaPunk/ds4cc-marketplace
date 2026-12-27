import { jsonBody, UserError } from "./lib";
import type { Authed } from "./media";

const base = "https://gmail.googleapis.com/gmail/v1/users/me";

export interface Mail {
  to?: string[];
  cc?: string[];
  bcc?: string[];
  subject?: string;
  body: string;
  /** Message to answer: keeps the thread, and fills in recipient and subject when they are left out. */
  reply_to?: string;
}

const header = (message: any, name: string): string =>
  message.payload?.headers?.find((h: any) => h.name.toLowerCase() === name.toLowerCase())?.value ?? "";

const summary = (m: any) => ({
  id: m.id,
  thread: m.threadId,
  from: header(m, "From"),
  to: header(m, "To"),
  subject: header(m, "Subject"),
  date: header(m, "Date"),
  labels: m.labelIds,
  snippet: m.snippet,
});

export async function gmailSearch(google: Authed, query: string, page?: string) {
  const params = new URLSearchParams({ q: query, maxResults: "15", ...(page ? { pageToken: page } : {}) });
  const list: any = await (await google(`${base}/messages?${params}`)).json();
  const fields = "format=metadata&metadataHeaders=From&metadataHeaders=To&metadataHeaders=Subject&metadataHeaders=Date";
  const messages = await Promise.all(
    (list.messages ?? []).map(async (m: any) => summary(await (await google(`${base}/messages/${m.id}?${fields}`)).json())),
  );
  return { messages, next_page: list.nextPageToken };
}

const strip = (html: string) =>
  html
    .replace(/<(script|style|head)\b[\s\S]*?<\/\1>/gi, "")
    .replace(/<(br|\/p|\/div|\/tr|\/li|\/h\d)\b[^>]*>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/[ \t]+/g, " ")
    .replace(/\s*\n\s*\n\s*/g, "\n\n")
    .trim();

export function content(message: any) {
  const found: Record<string, string> = {};
  const attachments: { name: string; mime: string; size: number }[] = [];
  const walk = (part: any) => {
    if (part.filename) attachments.push({ name: part.filename, mime: part.mimeType, size: part.body?.size ?? 0 });
    else if (part.body?.data) found[part.mimeType] ??= Buffer.from(part.body.data, "base64url").toString();
    part.parts?.forEach(walk);
  };
  if (message.payload) walk(message.payload);
  return { ...summary(message), text: found["text/plain"] ?? strip(found["text/html"] ?? ""), attachments };
}

export async function gmailThread(google: Authed, id: string) {
  const thread: any = await (await google(`${base}/threads/${encodeURIComponent(id)}?format=full`)).json();
  return (thread.messages ?? []).map(content);
}

const encodeWord = (text: string) => (/^[\x20-\x7e]*$/.test(text) ? text : words(text));
/** RFC 2047 allows 75 characters in an encoded word, so long text becomes several. */
function words(text: string): string {
  const out: string[] = [];
  let chunk = "";
  for (const char of text) {
    if (Buffer.byteLength(chunk + char) > 42) {
      out.push(chunk);
      chunk = "";
    }
    chunk += char;
  }
  return [...out, chunk].map((w) => `=?UTF-8?B?${Buffer.from(w).toString("base64")}?=`).join("\r\n ");
}

const address = (value: string) => {
  const named = /^\s*"?([^"<]*?)"?\s*<([^<>\s]+@[^<>\s]+)>\s*$/.exec(value);
  if (named) return named[1] && !/^[\w .'-]*$/.test(named[1]) ? `${words(named[1])} <${named[2]}>` : `${named[1]} <${named[2]}>`.trim();
  if (/^[^\s<>,;]+@[^\s<>,;]+$/.test(value.trim())) return value.trim();
  throw new UserError(`Not an email address: ${value}`);
};

export function mime(mail: Required<Pick<Mail, "to" | "subject" | "body">> & Mail, reply?: { id: string; references: string }): string {
  const lines: [string, string | undefined][] = [
    ["To", mail.to.map(address).join(", ")],
    ["Cc", mail.cc?.map(address).join(", ")],
    ["Bcc", mail.bcc?.map(address).join(", ")],
    ["Subject", encodeWord(mail.subject.replace(/[\r\n]+/g, " "))],
    ["In-Reply-To", reply?.id],
    ["References", reply && `${reply.references} ${reply.id}`.trim()],
    ["MIME-Version", "1.0"],
    ["Content-Type", 'text/plain; charset="UTF-8"'],
    ["Content-Transfer-Encoding", "base64"],
  ];
  const body = Buffer.from(mail.body).toString("base64").replace(/.{76}/g, "$&\r\n");
  return `${lines.flatMap(([name, value]) => (value ? [`${name}: ${value}`] : [])).join("\r\n")}\r\n\r\n${body}`;
}

export async function gmailWrite(google: Authed, mail: Mail, send: boolean) {
  let reply: { id: string; references: string } | undefined;
  let threadId: string | undefined;
  let { to, subject } = mail;
  if (mail.reply_to) {
    const fields = ["From", "Reply-To", "Subject", "Message-ID", "References"].map((h) => `metadataHeaders=${h}`).join("&");
    const original: any = await (await google(`${base}/messages/${encodeURIComponent(mail.reply_to)}?format=metadata&${fields}`)).json();
    threadId = original.threadId;
    const flat = (name: string) => header(original, name).replace(/\s+/g, " ").trim();
    reply = { id: flat("Message-ID"), references: flat("References") };
    to ??= [flat("Reply-To") || flat("From")];
    subject ??= flat("Subject").replace(/^(re:\s*)?/i, "Re: ");
  }
  if (!to?.length) throw new UserError("At least one recipient is required");
  const raw = Buffer.from(mime({ ...mail, to, subject: subject ?? "" }, reply)).toString("base64url");
  const message = { raw, ...(threadId ? { threadId } : {}) };
  const result: any = await (
    await google(send ? `${base}/messages/send` : `${base}/drafts`, jsonBody(send ? message : { message }))
  ).json();
  return send ? { sent: result.id, to } : { draft: result.id, to };
}
