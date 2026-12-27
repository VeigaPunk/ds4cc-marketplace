# Privacy

This covers the xsnapshot plugin and the service it connects to, <https://xsnapshot.app>. VeigaPunk runs
the service on Cloudflare. The plugin itself stores nothing and has no telemetry. It runs nothing on your
computer and collects nothing from it.

- **What signing in shares.** You sign in with a provider, such as GitHub, or with an email address and a
  password. The site stores a hash of your account id or email address, not the address itself. Your
  provider name or email address is kept as a label in a signed cookie in your browser. A password is
  stored only as a salted hash.
- **What xsnapshot stores.** The snapshots you publish: the machine's name, hardware, packages, services,
  and config file paths with hashes, but no file contents. Also your username if you set one, your marks,
  and dates. For each app you connect: its name, the host it returned to, a hash of its client id, what you
  allowed and dates. Tokens given to an app are not stored, and neither is which snapshots it read.
  To limit sign-in attempts it keeps counters under hashes of the email address and the IP address.
- **What others can open.** Anyone with a snapshot's link can open it. If you set a username, anyone who
  knows it can open the snapshots kept in your account.
- **What Claude sees.** The answers of the tools it calls: the parts of your snapshots it asked for. Your
  Claude provider handles those under its own policy.
- **Who else gets data.** Cloudflare hosts the service, and your sign-in provider handles the sign-in.
  Your data is not sold, and there are no analytics or advertising.
- **How long.** A snapshot in an account expires after 180 days, and an account keeps the last 10. A
  connection stops working after 90 days without use; its record may stay until you next connect an app.
- **How to remove it.** Disconnect Claude at <https://xsnapshot.app/oauth/agents>. On the
  [account page](https://xsnapshot.app/account) you can delete a snapshot or the whole account, which also
  ends every connection and removes the password hash of an email account. The sign-in counters remain, as
  does a note that a username was once used; ask below to have them deleted. An email account deleted
  before 27 December 2026 kept its password hash: sign in once more and delete the account again.

Questions and requests: <https://github.com/VeigaPunk/ds4cc-marketplace/issues>. Issues are public, so
leave private details out.
