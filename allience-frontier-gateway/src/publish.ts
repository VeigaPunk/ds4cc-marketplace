import { ApiError, call, jsonBody, sleep, UserError } from "./lib";
import { type Authed, type Media, pieces, slice } from "./media";

export const platforms = ["x", "instagram", "tiktok", "youtube"] as const;
export type Platform = (typeof platforms)[number];

export interface Target {
  platform: Platform;
  text: string;
  /** The platforms' own label for media that is AI-made and looks real. The owner answers; nothing is guessed. */
  made_with_ai?: boolean;
  story?: boolean; // instagram
  title?: string; // youtube
  privacy?: "public" | "unlisted" | "private"; // youtube
  made_for_kids?: boolean; // youtube
  tags?: string[]; // youtube
}

export interface Context {
  /** Fetches with the platform account's token. */
  authed: Authed;
  google: Authed;
  user: string;
  /** A public address of a file that works for an hour. */
  link(media: Media): Promise<string>;
  /** Called right before the request that publishes. From then on, a retry could post twice. */
  commit(): void;
}

export interface Published {
  url?: string;
  id?: string;
  note?: string;
}

const isVideo = (media: Media) => media.mime.startsWith("video/");
const isImage = (media: Media) => media.mime.startsWith("image/");
const MB = 1024 * 1024;

/** What a platform would certainly refuse. Checked for every platform before anything is posted. */
export function problems(target: Target, media: Media[]): string[] {
  const found: string[] = [];
  const need = (ok: boolean, message: string) => ok || found.push(`${target.platform}: ${message}`);
  const videos = media.filter(isVideo);
  need(
    media.every((m) => isVideo(m) || isImage(m)),
    `only images and videos can be posted, not ${media.find((m) => !isVideo(m) && !isImage(m))?.mime || "this file type"}`,
  );
  need(
    media.length === 0 || target.platform === "tiktok" || typeof target.made_with_ai === "boolean",
    "say whether the media is AI-made (made_with_ai: true or false)",
  );
  switch (target.platform) {
    case "x":
      need(target.text.trim() !== "" || media.length > 0, "a post needs text or media");
      need(media.length <= 4, "at most 4 images");
      need(videos.length === 0 || media.length === 1, "one video and nothing else, or up to 4 images");
      need(
        media.every((m) => m.size <= (isVideo(m) ? 512 * MB : m.mime === "image/gif" ? 15 * MB : 5 * MB)),
        "images up to 5 MB, GIFs up to 15 MB, videos up to 512 MB",
      );
      need(media.length < 2 || media.every((m) => m.mime !== "image/gif"), "a GIF has to be the only file");
      break;
    case "instagram":
      need(media.length > 0, "a post needs an image or a video");
      need(media.length <= 10, "at most 10 files in a carousel");
      need(!target.story || media.length === 1, "a story takes one file");
      need(
        media.every((m) => isVideo(m) || m.mime === "image/jpeg"),
        "images have to be JPEG",
      );
      need(target.text.length <= 2200, "the caption is longer than 2,200 characters");
      break;
    case "tiktok":
      need(media.length === 1 && videos.length === 1, "one video is required");
      need(
        videos.every((m) => ["video/mp4", "video/quicktime", "video/webm"].includes(m.mime)),
        "the video has to be MP4, MOV or WebM",
      );
      break;
    case "youtube":
      need(media.length === 1 && videos.length === 1, "one video is required");
      need(!!target.title?.trim() && target.title.length <= 100, "a title of 1 to 100 characters is required");
      need(!!target.privacy, "privacy is required: public, unlisted or private");
      need(Buffer.byteLength(target.text) <= 5000, "the description is longer than 5,000 bytes");
      break;
  }
  return found;
}

/** Things worth saying before a post goes out. */
export function notes(target: Target): string[] {
  if (target.platform === "x" && /https?:\/\/|\b[\w-]+\.(com|net|org|io|dev|app|ai|co|br)\b/i.test(target.text)) {
    return ["X charges $0.20 for a post with a link, against $0.015 without one."];
  }
  if (target.platform === "tiktok") {
    return [`TikTok receives a draft. Finish it from the notification in the TikTok app; the caption is not sent.${target.made_with_ai ? " Turn on the AI-generated label there." : ""}`];
  }
  return [];
}

/** Repeats `check` until it returns something. */
async function until<T>(what: string, minutes: number, check: () => Promise<T | undefined>, delay = 5000): Promise<T> {
  for (const end = Date.now() + minutes * 60_000; Date.now() < end; await sleep(delay)) {
    const result = await check();
    if (result !== undefined) return result;
  }
  throw new UserError(`${what} was not ready after ${minutes} minutes`);
}

const json = async (response: Promise<Response>): Promise<any> => (await response).json();

async function xMedia(c: Context, media: Media): Promise<string> {
  const base = "https://api.x.com/2/media/upload";
  if (isImage(media) && media.mime !== "image/gif") {
    const form = new FormData();
    form.set("media", new Blob([await slice(media, c.google, 0, media.size)], { type: media.mime }), "image");
    form.set("media_category", "tweet_image");
    form.set("media_type", media.mime);
    return (await json(c.authed(base, { method: "POST", body: form }))).data.id;
  }
  const { data } = await json(
    c.authed(
      `${base}/initialize`,
      jsonBody({ media_type: media.mime, total_bytes: media.size, media_category: isVideo(media) ? "tweet_video" : "tweet_gif" }),
    ),
  );
  for (const [index, [start, end]] of pieces(media.size, 7 * MB).entries()) {
    const form = new FormData();
    form.set("segment_index", String(index));
    form.set("media", new Blob([await slice(media, c.google, start, end)]), "chunk");
    await (await c.authed(`${base}/${data.id}/append`, { method: "POST", body: form })).body?.cancel();
  }
  let info = (await json(c.authed(`${base}/${data.id}/finalize`, { method: "POST" }))).data?.processing_info;
  await until("The video on X", 10, async () => {
    if (!info || info.state === "succeeded") return true;
    if (info.state === "failed") throw new UserError(`X could not process the video: ${info.error?.message ?? "no reason given"}`);
    await sleep(Math.min(info.check_after_secs ?? 5, 30) * 1000);
    info = (await json(c.authed(`${base}?command=STATUS&media_id=${data.id}`))).data?.processing_info;
    return undefined;
  }, 0);
  return data.id;
}

async function x(c: Context, target: Target, media: Media[]): Promise<Published> {
  const media_ids: string[] = [];
  for (const file of media) media_ids.push(await xMedia(c, file));
  c.commit();
  const { data } = await json(
    c.authed(
      "https://api.x.com/2/tweets",
      jsonBody({
        ...(target.text ? { text: target.text } : {}),
        ...(media_ids.length ? { media: { media_ids }, made_with_ai: target.made_with_ai === true } : {}),
      }),
    ),
  );
  return { id: data.id, url: `https://x.com/i/status/${data.id}` };
}

async function instagram(c: Context, target: Target, media: Media[]): Promise<Published> {
  const base = "https://graph.instagram.com";
  const container = async (fields: Record<string, unknown>): Promise<string> =>
    (await json(c.authed(`${base}/${c.user}/media`, jsonBody(fields)))).id;
  const ready = (id: string) =>
    until("The media on Instagram", 10, async () => {
      const { status_code, status } = await json(c.authed(`${base}/${id}?fields=status_code,status`));
      if (status_code === "ERROR" || status_code === "EXPIRED") throw new UserError(`Instagram could not process the media: ${status}`);
      return status_code === "FINISHED" || undefined;
    });

  const single = media.length === 1;
  const ids: string[] = [];
  for (const file of media) {
    const url = await c.link(file);
    const kind = target.story ? "STORIES" : !isVideo(file) ? undefined : single ? "REELS" : "VIDEO";
    ids.push(
      await container({
        [isVideo(file) ? "video_url" : "image_url"]: url,
        ...(kind ? { media_type: kind } : {}),
        is_ai_generated: target.made_with_ai === true,
        ...(single ? { caption: target.text } : { is_carousel_item: true }),
      }),
    );
  }
  for (const id of ids) await ready(id);
  let creation_id = ids[0]!;
  if (!single) {
    creation_id = await container({ media_type: "CAROUSEL", children: ids.join(","), caption: target.text });
    await ready(creation_id);
  }
  c.commit();
  const { id } = await json(c.authed(`${base}/${c.user}/media_publish`, jsonBody({ creation_id })));
  // The post is out. A missing link must not turn it into a failure.
  const url = await json(c.authed(`${base}/${id}?fields=permalink`)).then((r) => r.permalink, () => undefined);
  return { id, url };
}

async function tiktok(c: Context, target: Target, [video]: Media[]): Promise<Published> {
  const base = "https://open.tiktokapis.com/v2/post/publish";
  const size = 20 * MB;
  const parts = pieces(video!.size, size, true);
  const result = await json(
    c.authed(
      `${base}/inbox/video/init/`,
      jsonBody({
        source_info: {
          source: "FILE_UPLOAD",
          video_size: video!.size,
          chunk_size: Math.min(size, video!.size),
          total_chunk_count: parts.length,
        },
      }),
    ),
  );
  const { publish_id, upload_url } = result.data;
  for (const [start, end] of parts) {
    if (end === video!.size) c.commit();
    const body = await slice(video!, c.google, start, end);
    const headers = { "content-type": video!.mime, "content-range": `bytes ${start}-${end - 1}/${video!.size}` };
    await (await call("TikTok", upload_url, { method: "PUT", headers, body }, 300_000)).body?.cancel();
  }
  await until("The video on TikTok", 10, async () => {
    const { data } = await json(c.authed(`${base}/status/fetch/`, jsonBody({ publish_id })));
    // Status 422 stands for a definite "no": TikTok reports it in a successful answer.
    if (data.status === "FAILED") throw new ApiError("TikTok", 422, data.fail_reason);
    return ["SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"].includes(data.status) || undefined;
  });
  return { id: publish_id, note: `Draft sent. Finish it from the notification in the TikTok app.${target.text ? ` Caption: ${target.text}` : ""}` };
}

async function youtube(c: Context, target: Target, [video]: Media[]): Promise<Published> {
  const session = await c.authed("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", {
    ...jsonBody(
      {
        snippet: { title: target.title, description: target.text, ...(target.tags ? { tags: target.tags } : {}) },
        status: {
          privacyStatus: target.privacy,
          containsSyntheticMedia: target.made_with_ai === true,
          ...(target.made_for_kids === undefined ? {} : { selfDeclaredMadeForKids: target.made_for_kids }),
        },
      },
      { "x-upload-content-type": video!.mime, "x-upload-content-length": String(video!.size) },
    ),
  });
  const address = session.headers.get("location");
  if (!address?.startsWith("https://www.googleapis.com/")) throw new UserError("YouTube did not open an upload");
  let answer: Response | undefined;
  for (const [start, end] of pieces(video!.size, 30 * MB)) {
    if (end === video!.size) c.commit();
    const body = await slice(video!, c.google, start, end);
    const headers = { "content-range": `bytes ${start}-${end - 1}/${video!.size}` };
    answer = await c.authed(address, { method: "PUT", headers, body }, 300_000);
    if (answer.status === 308) {
      const received = Number(answer.headers.get("range")?.split("-")[1]) + 1;
      if (received !== end) throw new UserError("YouTube did not take the whole piece of the video. Try again.");
    }
  }
  const { id } = (await answer!.json()) as { id: string };
  return { id, url: `https://youtu.be/${id}` };
}

export const publish = (c: Context, target: Target, media: Media[]): Promise<Published> =>
  ({ x, instagram, tiktok, youtube })[target.platform](c, target, media);
