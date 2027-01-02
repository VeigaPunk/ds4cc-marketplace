# Allience Frontier Gateway (`afg`)

**One address for your accounts and services, that you run yourself.** The gateway connects
straight to Gmail, Google Drive, YouTube, X, Instagram, TikTok and any other service, with
developer apps and keys that you own. No Zapier, Buffer or other company sits in between, so
nothing limits you to the part of a service that such a company chose to support.

It is one Cloudflare Worker for one owner, and it has two doors:

| Door | For | How |
| --- | --- | --- |
| `https://<your gateway>/mcp` | Agents: Claude, or anything else that speaks MCP | Sign in once with your owner password |
| `https://<your gateway>/v1/…` | Command-line tools, such as the [ytchan pipeline](#with-the-ytchan-pipeline) | A key from the panel. Plain HTTPS, no MCP |

The panel at `https://<your gateway>/` is where you connect accounts, add services, post and create keys.

Independent project. Not affiliated with Google, X, Meta, TikTok, Cloudflare or integrations.sh.

## What an agent can do

| Tool | What it does |
| --- | --- |
| `status` | Which accounts and services are connected |
| `post`, `posts`, `cancel_post` | Post to X, Instagram, TikTok (as a draft) and YouTube, now or at a set time |
| `media_upload` | Take an image or video from the agent's computer into your Drive, ready to post |
| `gmail_search`, `gmail_thread`, `gmail_draft`, `gmail_send` | Read, draft and send mail |
| `drive_search`, `drive_read`, `drive_create` | Find, read and create Drive files |
| `service_find`, `service_read`, `service_call` | **Everything else**: any operation of any connected service |
| `integrations_search` | Look up which APIs and MCP servers a company offers, in the [integrations.sh](https://integrations.sh) registry |

`service_find` searches the full map of each service. The gateway builds that map from the
service's own description: an OpenAPI document, a Google discovery document, a GraphQL schema or
the tool list of an MCP server. X alone has several hundred operations there, and each Google
API has all of its methods. `service_read` runs only operations that read. `service_call` runs any.

`post` checks every platform first and posts nothing if one would refuse. Without `execute: true`
it only describes what it would send. It asks whether the media is AI-made and sets each
platform's own label (`made_with_ai` on X, `containsSyntheticMedia` on YouTube,
`is_ai_generated` on Instagram).

## Set it up

You need a Cloudflare account (the free plan is enough) and Node 22.

```sh
git clone --depth 1 https://github.com/VeigaPunk/ds4cc-marketplace
cd ds4cc-marketplace/allience-frontier-gateway
npm ci
npx wrangler login
npx wrangler secret put OWNER_PASSWORD   # at least 20 characters; this signs you in
npx wrangler secret put SEAL_KEY         # at least 32 random characters; this encrypts what is stored
npx wrangler deploy                      # prints your gateway's address
```

Keep `SEAL_KEY` somewhere safe. Without it the stored tokens cannot be opened, and every account
has to be connected again.

Then open the address, sign in, and connect what you use. Each platform asks you to create a
developer app once. The panel shows the redirect address to give it.

| Account | Where | What to know |
| --- | --- | --- |
| Google | [Google Cloud console](https://console.cloud.google.com/auth/clients): an OAuth client of type "Web application". Turn on the Gmail, Drive and YouTube Data APIs | While the consent screen is in testing, Google ends the sign-in after 7 days. Publish it, or use it as an app for your own account only, to keep it |
| X | [X developer console](https://console.x.com): an app with OAuth 2.0 as a confidential client | X charges per use from prepaid credits. A post costs $0.015, or $0.20 when it contains a link (checked December 2026) |
| Instagram | [Meta for Developers](https://developers.facebook.com/apps): an app with "Instagram API with Instagram Login". The Instagram account has to be a professional one | Images have to be JPEG. Instagram fetches media from an address, so the gateway serves the file for an hour under a signed link |
| TikTok | [TikTok for Developers](https://developers.tiktok.com/apps): an app with Login Kit and the Content Posting API, scope `video.upload` | Posts arrive as a draft in your TikTok inbox, and you finish them in the app. TikTok does not approve direct posting for a tool that manages your own account |

### Connect an agent

Add `https://<your gateway>/mcp` as a custom connector (Claude) or as a remote MCP server. The
agent sends you to the gateway, you sign in and allow it, and that is all. The gateway speaks the
2026-07-28 MCP revision and still answers older clients.

In Claude Code, the plugin does the same: `/plugin marketplace add VeigaPunk/ds4cc-marketplace`, then
`/plugin install allience-frontier-gateway@ds4cc`. It asks for your gateway's address.

### Post from Open Design

[Open Design](https://github.com/nexu-io/open-design) makes the image or video, and the gateway
posts it. In Open Design, open Settings, then External MCP:

1. Choose **Add server**, then **Custom server**, and set the transport to **streamable HTTP**.
2. Enter `https://<your gateway>/mcp` as the URL, choose **Managed OAuth** and save.
3. Choose **Connect** and sign in with your owner password.

Then install the **AFG Post** plugin, which lives in [`open-design/afg-post`](open-design/afg-post/):

```sh
od plugin install github:VeigaPunk/ds4cc-marketplace/allience-frontier-gateway/open-design/afg-post
```

It prepares the deliverable for each platform, uploads it with `media_upload`, shows you the post
and sends it after you approve. In OPD Studio, the phone app for Open Design, a project's **Post**
section starts the same plugin. Open Design passes HTTP servers on to Claude Code, CodeBuddy,
OpenCode and MiMo.

### Add any other service

In the panel, search integrations.sh for the company and pick its MCP server, its API or its
GraphQL endpoint, or enter an address yourself. A service that needs a key gets it sealed in the
gateway. A service that has you sign in sends you there once.

## With the ytchan pipeline

[ytchan](https://github.com/VeigaPunk/trndsttr-media) (`media`) renders, checks and publishes
video from the command line. It speaks no MCP and reads each platform's token from its
environment. Those tokens last an hour (YouTube), two hours (X) or a day (TikTok), and nothing in
ytchan renews them. The gateway does, so it hands them over:

```sh
install -m 755 bin/afg-token ~/.local/bin/afg-token   # one file, Python standard library only
afg-token --save https://<your gateway>               # asks for a key that you create in the panel

afg-token --run -- media channels                     # YouTube, X and TikTok show as ready
afg-token --run -- media publish job.json --execute --yes
```

| ytchan reads | The gateway hands out |
| --- | --- |
| `YOUTUBE_ACCESS_TOKEN` | The Google account's token (scope `youtube.upload`) |
| `X_USER_ACCESS_TOKEN` | The X account's token (`tweet.write`, `media.write`) |
| `TIKTOK_ACCESS_TOKEN` | The TikTok account's token (`video.upload`: use `"privacy": "draft"` in the job) |
| `INSTAGRAM_ACCESS_TOKEN` | Not handed out. ytchan uploads Reels through Facebook Login, and the gateway signs in with Instagram Login, which is a different token. Keep ytchan's own token for Instagram |

A token is good for at least 20 minutes when it is handed out. The two sides also share one
record of what is out, so a file is not posted twice:

```sh
afg-token --ledger out/afg-evidence        # what the gateway posted, one file per post
media ledger import out/afg-evidence/*.json
```

That covers posts of a single Drive file, because Drive reports the file's SHA-256 and ytchan's
ledger identifies a post by it. The gateway does not see ytchan's ledger.

Which one to use: ytchan when a file has to be rendered and checked for each platform, on a
computer. The gateway's `post` when the file is ready, or from a chat on your phone.

## xsnap

[xsnap](https://xsnap.app) is a frozen, public snapshot of your X posts. The gateway lists it as a
built-in service named `xsnap` that needs no account and no key, and only reads. It loads
`https://xsnap.app/api/openapi.json`. Until xsnap publishes that description the service shows
0 operations, and a path still works: `service_read` with `GET /<handle>/tweets.json`. The gateway
never writes to xsnap, and posting to X does not change a snapshot.

## Limits

- One owner. There are no other users, and no sharing.
- A file to post has to be in Google Drive or at an https address. The gateway reads it in pieces
  and stores no media. `media_upload` puts a file from the agent's computer in Drive: the bytes go
  straight to Google, at an address that takes that one file. Google has to be connected for it.
- One post is sent at a time. A video that takes more than 15 minutes to transfer fails.
- A post whose answer was lost is marked `unknown` and is never sent again by itself.
- `service_call` can do whatever the service's API allows. The agent's client asks you first.

## Security

- Tokens, app keys and service keys are encrypted with AES-256-GCM under `SEAL_KEY`, each bound to
  its place. A key for tools is stored as a hash and shown once.
- The gateway follows no redirect with a credential, and a call cannot leave a service's address
  or replace its credential headers.
- `/v1/tokens` returns live access tokens to whoever holds a tool key. Create one key per
  computer, and delete a key in the panel to end it.
- Changing `OWNER_PASSWORD` signs out every browser.

## Develop

```sh
npm run check    # types
npm test         # unit tests, and the afg-token tests against a local fake gateway
npm run e2e      # starts a local gateway and walks sign-in, the panel, tool keys and an agent
npm run dev      # http://127.0.0.1:8787, with OWNER_PASSWORD and SEAL_KEY in .dev.vars
```

The tests contact no platform. Posting, mail and Drive have not been run against the real
services from this repository: that needs your own apps and accounts.

MIT. See [PRIVACY.md](PRIVACY.md).
