# Privacy

This covers the xsnap plugin and the service it connects to, <https://xsnap.app>. VeigaPunk runs the
service on Cloudflare. The plugin itself stores nothing and has no telemetry.

- **What signing in shares.** You sign in on X. xsnap receives your X user id, handle and name, and does
  not ask for your email. It does not keep X's tokens, and it cannot post, follow or read direct messages.
- **What xsnap stores.** Your X user id, handle and name; the snapshot you publish (posts, images,
  profile) with your notes and edits; and one record for each app you connect: its name, its address,
  what you allowed and when. Tokens given to an app are not stored.
- **What is public.** A published snapshot, its notes and profile edits can be read by anyone, with or
  without this plugin.
- **What Claude sees.** The answers of the tools it calls: your posts, notes, profile and counts. Your
  Claude provider handles those under its own policy.
- **Who else gets data.** Cloudflare hosts the service, and X handles the sign-in. Your data is not sold,
  and there is no advertising.
- **How long.** A connection ends when you disconnect it, or after 90 days without use. A snapshot stays
  until you unpublish it.
- **How to remove it.** Disconnect Claude at <https://xsnap.app/oauth/agents>. **Unpublish** in the
  [studio](https://xsnap.app/app/) deletes the page, its images, notes and kept copies. The record of your
  X user id, handle and name remains; ask below to have it deleted.

Questions and requests: <https://github.com/VeigaPunk/ds4cc-marketplace/issues>. Issues are public, so
leave private details out.
