# Privacy

The gateway is published by VeigaPunk as source code. You run it on your own Cloudflare account.
The author runs no server for it and receives no data: there is no telemetry or analytics.
The plugin stores only the address you enter, in your Claude Code settings, and connects only to it.

- **What it stores**, in your Cloudflare account: the tokens of the accounts you connect, the app
  keys you enter and the keys of services you add, all encrypted with your `SEAL_KEY`; the list
  of operations of each service; your posts of the last 90 days with their text, state and link;
  and the sign-ins of agents you allowed. It stores no mail, no Drive content and no media.
- **Where it sends data.** Only to the services you connect, when you or your agent ask: Google,
  X, Instagram, TikTok and the services you add. A search in the panel or with
  `integrations_search` sends the search words to integrations.sh.
- **What an agent sees.** The answers of the tools it calls: mail, files, posts and API answers.
  The agent's provider handles those under its own policy.
- **What a tool key gives.** Whoever holds one can fetch live access tokens of your connected
  accounts. Delete the key in the panel to end that.
- **How to remove everything.** Disconnect the accounts in the panel, then delete the Worker and
  its storage in the Cloudflare dashboard. Revoke the apps' access at each platform.

Questions: <https://github.com/VeigaPunk/ds4cc-marketplace/issues>
