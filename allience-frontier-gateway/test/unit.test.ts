import { describe, expect, it } from "vitest";
import { address, discovery, graphqlWrites, openapi, rank, safeHeaders } from "../src/catalog";
import { mime } from "../src/gmail";
import { seal, sign, unseal, verify } from "../src/lib";
import { driveId, driveUpload, type Media, pieces } from "../src/media";
import { needsRefresh } from "../src/providers";
import { notes, problems, type Target } from "../src/publish";

const KEY = "k".repeat(40);
const file = (mime: string, size = 1000, name = "f"): Media => ({ ref: "drive:1", name, mime, size });
const MB = 1024 * 1024;

describe("sealed and signed values", () => {
  it("opens only with the same key and in the same place", async () => {
    const sealed = await seal(KEY, "account:x", { access: "secret" });
    expect(sealed).not.toContain("secret");
    expect(await unseal(KEY, "account:x", sealed)).toEqual({ access: "secret" });
    await expect(unseal(KEY, "account:google", sealed)).rejects.toThrow(/do not open/);
    await expect(unseal("z".repeat(40), "account:x", sealed)).rejects.toThrow(/do not open/);
  });
  it("refuses a short key", async () => {
    await expect(seal("short", "a", 1)).rejects.toThrow(/SEAL_KEY/);
  });
  it("rejects a changed, expired or repurposed token", async () => {
    const token = await sign(KEY, "media", { ref: "drive:1" }, 60);
    expect(await verify(KEY, "media", token)).toMatchObject({ ref: "drive:1" });
    expect(await verify(KEY, "session", token)).toBeNull();
    const [payload, signature] = token.split(".");
    const forged = Buffer.from(JSON.stringify({ ref: "drive:2", exp: 9e9 })).toString("base64url");
    expect(await verify(KEY, "media", `${forged}.${signature}`)).toBeNull();
    expect(await verify(KEY, "media", `${payload}.`)).toBeNull();
    expect(await verify(KEY, "media", await sign(KEY, "media", {}, -1))).toBeNull();
  });
});

describe("checks before a post", () => {
  const check = (target: Partial<Target> & Pick<Target, "platform">, media: Media[] = []) => problems({ text: "", ...target }, media);
  it("lets a text post to X through and wants text or media", () => {
    expect(check({ platform: "x", text: "hello" })).toEqual([]);
    expect(check({ platform: "x" })).toEqual(["x: a post needs text or media"]);
  });
  it("asks whether media is AI-made instead of guessing", () => {
    expect(check({ platform: "x" }, [file("image/png")])).toEqual(["x: say whether the media is AI-made (made_with_ai: true or false)"]);
    expect(check({ platform: "x", made_with_ai: false }, [file("image/png")])).toEqual([]);
    expect(check({ platform: "tiktok" }, [file("video/mp4")])).toEqual([]);
  });
  it("applies X's media limits", () => {
    const ok = { platform: "x", made_with_ai: false } as const;
    expect(check(ok, [file("image/png", 6 * MB)])).toEqual(["x: images up to 5 MB, GIFs up to 15 MB, videos up to 512 MB"]);
    expect(check(ok, [file("video/mp4"), file("image/png")])).toEqual(["x: one video and nothing else, or up to 4 images"]);
    expect(check(ok, Array(5).fill(file("image/png")))).toContain("x: at most 4 images");
  });
  it("takes only JPEG images on Instagram", () => {
    expect(check({ platform: "instagram", made_with_ai: false }, [file("image/png")])).toEqual(["instagram: images have to be JPEG"]);
    expect(check({ platform: "instagram", made_with_ai: true }, [file("image/jpeg"), file("video/mp4")])).toEqual([]);
    expect(check({ platform: "instagram" })).toContain("instagram: a post needs an image or a video");
  });
  it("requires a title and an explicit privacy on YouTube", () => {
    const video = [file("video/mp4")];
    expect(check({ platform: "youtube", made_with_ai: false }, video)).toEqual([
      "youtube: a title of 1 to 100 characters is required",
      "youtube: privacy is required: public, unlisted or private",
    ]);
    expect(check({ platform: "youtube", made_with_ai: false, title: "T", privacy: "private" }, video)).toEqual([]);
  });
  it("refuses a file that is neither image nor video", () => {
    expect(check({ platform: "x", made_with_ai: false }, [file("application/pdf")])[0]).toMatch(/only images and videos/);
  });
  it("warns about the price of a link on X and about TikTok drafts", () => {
    expect(notes({ platform: "x", text: "see https://example.com" })[0]).toMatch(/\$0\.20/);
    expect(notes({ platform: "x", text: "no link" })).toEqual([]);
    expect(notes({ platform: "tiktok", text: "", made_with_ai: true })[0]).toMatch(/draft.*AI-generated label/);
  });
});

describe("upload pieces", () => {
  it("covers every byte once", () => {
    expect(pieces(10, 4)).toEqual([[0, 4], [4, 8], [8, 10]]);
    expect(pieces(8, 4)).toEqual([[0, 4], [4, 8]]);
    expect(pieces(3, 4)).toEqual([[0, 3]]);
  });
  it("merges the remainder into the last piece, as TikTok counts chunks", () => {
    expect(pieces(10, 4, true)).toEqual([[0, 4], [4, 10]]);
    expect(pieces(3, 4, true)).toEqual([[0, 3]]);
  });
  it("reads a Drive id from the usual links", () => {
    expect(driveId("drive:abc")).toBe("abc");
    expect(driveId("https://drive.google.com/file/d/1AbC-d_e/view?usp=sharing")).toBe("1AbC-d_e");
    expect(driveId("https://drive.google.com/open?id=xyz")).toBe("xyz");
    expect(driveId("https://example.com/file/d/abc")).toBeNull();
  });
});

describe("an upload from the agent's computer", () => {
  const address = "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id=abc";
  const google = (location?: string) => {
    const sent: { url: string; init: RequestInit }[] = [];
    const authed = async (url: string, init: RequestInit = {}) => {
      sent.push({ url, init });
      return new Response(null, { headers: location ? { location } : {} });
    };
    return { sent, authed };
  };

  it("opens one Drive upload and hands over its address", async () => {
    const { sent, authed } = google(address);
    const answer = await driveUpload(authed, "card.jpg", "image/jpeg", 1234, "folder1");
    expect(answer.upload_url).toBe(address);
    expect(sent).toHaveLength(1);
    expect(sent[0]!.url).toContain("uploadType=resumable");
    expect(JSON.parse(sent[0]!.init.body as string)).toEqual({ name: "card.jpg", mimeType: "image/jpeg", parents: ["folder1"] });
    expect(sent[0]!.init.headers).toMatchObject({ "x-upload-content-type": "image/jpeg", "x-upload-content-length": "1234" });
  });
  it("takes only images and videos", async () => {
    const { sent, authed } = google(address);
    await expect(driveUpload(authed, "page.html", "text/html", 10)).rejects.toThrow(/Only images and videos/);
    expect(sent).toHaveLength(0);
  });
  it("hands over no address that is not Google's", async () => {
    await expect(driveUpload(google("https://example.com/up").authed, "a.png", "image/png", 10)).rejects.toThrow(/did not open/);
    await expect(driveUpload(google().authed, "a.png", "image/png", 10)).rejects.toThrow(/did not open/);
  });
});

describe("calls to any API", () => {
  const base = "https://api.example.com/v1";
  it("fills path and query", () => {
    expect(address(base, "/items/{id}", { path: { id: "a b/c" }, query: { tag: ["x", "y"], none: null } }).href).toBe(
      "https://api.example.com/v1/items/a%20b%2Fc?tag=x&tag=y",
    );
    expect(() => address(base, "/items/{id}", {})).toThrow(/Missing path parameter: id/);
  });
  it("never leaves the service or its base path", () => {
    expect(() => address(base, "/../admin", {})).toThrow(/leaves the service/);
    expect(() => address(base, "/%2e%2e/admin", {})).toThrow(/leaves the service/);
    expect(() => address(base, "//evil.example/x", {})).not.toThrow();
    expect(address(base, "//evil.example/x", {}).origin).toBe("https://api.example.com");
    expect(() => address(base, "/@evil.example", {})).not.toThrow();
    expect(address(base, "/@evil.example", {}).hostname).toBe("api.example.com");
  });
  it("keeps the caller from replacing credentials or routing headers", () => {
    expect(safeHeaders({ "x-trace": "1" })).toEqual({ "x-trace": "1" });
    for (const name of ["Authorization", "cookie", "Host", "X-HTTP-Method-Override", "Proxy-Authorization"]) expect(() => safeHeaders({ [name]: "v" })).toThrow(/cannot be set/);
    expect(() => safeHeaders({ "X-Api-Key": "mine" }, { "x-api-key": "theirs" })).toThrow(/cannot be set/);
  });
  it("tells a GraphQL read from a write", () => {
    expect(graphqlWrites("query { viewer { id } }")).toBe(false);
    expect(graphqlWrites("{ viewer { id } }")).toBe(false);
    expect(graphqlWrites("mutation { issueCreate(input: {}) { id } }")).toBe(true);
    expect(graphqlWrites("# note\nquery A { a }\nmutation B { b }")).toBe(true);
    expect(graphqlWrites('query { search(text: "mutation {") { id } }')).toBe(false);
    expect(graphqlWrites("subscription { x }")).toBe(true);
  });
});

describe("maps of what a service can do", () => {
  const spec = {
    openapi: "3.1.0",
    paths: {
      "/pets": {
        get: { operationId: "listPets", summary: "List pets", parameters: [{ name: "limit", in: "query", schema: { type: "integer" } }] },
        post: { operationId: "createPet", summary: "Create a pet", requestBody: { content: { "application/json": { schema: { $ref: "#/components/schemas/Pet" } } } } },
      },
      "/pets/{id}": { delete: { summary: "Delete a pet" } },
    },
    components: { schemas: { Pet: { type: "object", properties: { name: { type: "string" } } } } },
  };
  it("lists every OpenAPI operation and marks the ones that only read", () => {
    const operations = openapi(spec);
    expect(operations.map((o) => [o.id, o.method, o.path, o.read])).toEqual([
      ["listPets", "GET", "/pets", true],
      ["createPet", "POST", "/pets", false],
      [expect.any(String), "DELETE", "/pets/{id}", false],
    ]);
    expect(JSON.stringify(operations[1]!.schema)).toContain("name");
  });
  it("lists the methods of a Google discovery document", () => {
    const operations = discovery({
      discoveryVersion: "v1",
      servicePath: "drive/v3/",
      resources: { files: { methods: { list: { id: "drive.files.list", httpMethod: "GET", path: "files", description: "Lists files." } } } },
    });
    expect(operations).toHaveLength(1);
    expect(operations[0]).toMatchObject({ id: "drive.files.list", method: "GET", read: true });
    expect(operations[0]!.path).toMatch(/drive\/v3\/files$/);
  });
  it("ranks by the words asked for", () => {
    const found = rank(openapi(spec), "create pet", 2);
    expect(found[0]!.id).toBe("createPet");
    expect(rank(openapi(spec), "invoice", 5)).toEqual([]);
  });
});

describe("mail", () => {
  it("keeps a line break in the subject from adding a header", () => {
    const text = mime({ to: ["a@example.com"], subject: "Hi\r\nBcc: evil@example.com", body: "x" });
    expect(text.split("\r\n\r\n")[0]).not.toMatch(/^Bcc:/m);
  });
  it("refuses an address that carries a line break", () => {
    expect(() => mime({ to: ["a@example.com\r\nBcc: e@example.com"], subject: "s", body: "b" })).toThrow();
  });
  it("encodes a non-ASCII subject and body", () => {
    const text = mime({ to: ["Ana <ana@example.com>"], subject: "Olá ção", body: "é" });
    expect(text).toMatch(/Subject: =\?UTF-8\?B\?/);
    expect(Buffer.from(text.split("\r\n\r\n")[1]!, "base64").toString()).toBe("é");
  });
});

describe("token renewal", () => {
  const now = 1_800_000_000_000;
  const token = (expires: number, obtained = now) => ({ access: "a", expires, obtained });
  it("renews shortly before the end, or earlier when a tool needs time", () => {
    expect(needsRefresh("google", token(now + 10 * 60_000), now)).toBe(false);
    expect(needsRefresh("google", token(now + 4 * 60_000), now)).toBe(true);
    expect(needsRefresh("google", token(now + 10 * 60_000), now, 20 * 60_000)).toBe(true);
  });
  it("renews Instagram only when the token is a day old and has under 45 days left", () => {
    const day = 86_400_000;
    expect(needsRefresh("instagram", token(now + 60 * day, now - 2 * day), now)).toBe(false);
    expect(needsRefresh("instagram", token(now + 40 * day, now - 20 * day), now)).toBe(true);
    expect(needsRefresh("instagram", token(now + 40 * day, now - day / 2), now)).toBe(false);
  });
});
