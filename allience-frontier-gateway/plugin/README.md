# Allience Frontier Gateway for Claude

Connects Claude to a gateway that **you deploy yourself**: one Cloudflare Worker that talks to your
Gmail, Google Drive, YouTube, X, Instagram, TikTok and any other service with your own developer apps
and keys. The plugin holds no gateway of its own and is of no use without one.

Independent project. Not affiliated with Google, X, Meta, TikTok or Cloudflare.

## Install

```
/plugin marketplace add VeigaPunk/ds4cc-marketplace
/plugin install allience-frontier-gateway@ds4cc
```

- **You have a gateway:** enter its address ending in `/mcp` when the plugin asks. You can change it later
  with `/plugin configure allience-frontier-gateway@ds4cc`. Then run `/mcp`, choose `gateway` and sign in with your owner password in the browser.
- **You have none yet:** leave the address empty and run `/allience-frontier-gateway:setup`. It needs a
  Cloudflare account, for which the free plan is enough, and Node 22.

## Examples

- "Which of my accounts are connected?"
- "Find unread mail from Ana this week and draft a reply. Don't send it."
- "Check what posting this Drive video to YouTube and X would do."
- "Find the calendar operation that lists my events, and run it for tomorrow."

## What it connects to

Only the address you enter. The tools there read and draft mail, read and create Drive files, post to
social media and call the services you added. `post`, `gmail_send` and `service_call` reach other people
or change things, and are marked so that Claude asks you first. `post` describes what it would send
until it is told to execute.

The gateway, its source and its limits: <https://github.com/VeigaPunk/ds4cc-marketplace/tree/main/allience-frontier-gateway>

MIT. See [PRIVACY.md](PRIVACY.md). Questions: <https://github.com/VeigaPunk/ds4cc-marketplace/issues>
