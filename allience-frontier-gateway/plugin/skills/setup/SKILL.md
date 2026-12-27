---
name: setup
description: >
  Deploy the user's own Allience Frontier Gateway (afg) to their Cloudflare account and connect this
  plugin to it. Use when the user asks to set up, deploy or connect the gateway, or when its address is
  missing or does not answer.
license: MIT
---

# Set up the gateway

Configured address: `${user_config.gateway_url}` (empty or unresolved means none is set).

If there is an address, check it first: `curl -s -o /dev/null -w '%{http_code}' ADDRESS`. A 401 means that
it works and only the sign-in is missing: go to step 5.

1. Check for Node 22 or newer. Tell the user that this creates a Worker on their Cloudflare account, and
   go on only when they agree.
2. Get the source, unless it is there already:
   ```sh
   git clone --depth 1 https://github.com/VeigaPunk/ds4cc-marketplace
   cd ds4cc-marketplace/allience-frontier-gateway && npm ci
   ```
3. Ask the user to run these in their own terminal, because they sign in and type secrets there. Never
   ask for the values, and never read or generate them in the conversation:
   ```sh
   npx wrangler login
   npx wrangler secret put OWNER_PASSWORD   # at least 20 characters; signs them in
   npx wrangler secret put SEAL_KEY         # at least 32 random characters; keep a copy
   ```
   Without `SEAL_KEY` the stored accounts cannot be opened again.
4. Run `npx wrangler deploy`. It prints the gateway's address.
5. Ask the user to run `/plugin configure allience-frontier-gateway@ds4cc` and enter that address with
   `/mcp` at the end. (Installed from elsewhere, the part after `@` differs.) Then they run `/reload-plugins`, then run `/mcp`, choose `gateway` and sign in with the owner password
   in the browser.
6. Call the `status` tool. Accounts are connected in the panel at the gateway's address. The README in the
   source folder says what each platform needs.
