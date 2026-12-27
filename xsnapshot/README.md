# xsnapshot for Claude

[xsnapshot.app](https://xsnapshot.app) keeps a dated record of a PC: hardware, packages, services and
config paths. This plugin lets Claude look things up in yours, instead of reading a sheet that can hold
360,000 characters.

## Install

```
/plugin marketplace add VeigaPunk/ds4cc-marketplace
/plugin install xsnapshot@ds4cc
```

Then run `/mcp`, choose `xsnapshot` and sign in with your xsnapshot account. Pick **View**, or **View and
mark** to let Claude also mark your last known good snapshot.

You need a snapshot kept in your account. The collector runs on Linux; [xsnapshot.app](https://xsnapshot.app)
shows how to make and publish one.

## Examples

- "Which GPU and driver does my PC have?"
- "What changed on my machine between my last known good snapshot and the latest?"
- "Do I have docker, ripgrep and nodejs installed, and which versions?"
- "Mark the newest snapshot as my last known good." (needs **View and mark**)
- "What CPU is in xsnapshot.app/veigapunk?" (a published snapshot, no sign-in)

## What it connects to

| Part | Reaches | Does |
| --- | --- | --- |
| The `xsnapshot` MCP server | `https://xsnapshot.app/api/mcp`, signed in | `get_overview`, `read_section`, `search_snapshot`, `check_packages`, `compare_snapshots`, `list_snapshots` read the snapshots in your account. `mark_snapshot` changes which one is the last known good, or which one your username shows |
| The `xsnapshot` skill | `https://xsnapshot.app/api/read/…`, no sign-in | reads a snapshot that a link or a username already opens to anyone |

- It is a record of the capture day, not the state of the PC now, and it runs nothing on your computer.
- Config files are listed by path and hash. Their contents were never uploaded.
- It cannot publish or delete a snapshot, or change your username.

See or end Claude's access at [xsnapshot.app/oauth/agents](https://xsnapshot.app/oauth/agents).

MIT. See [PRIVACY.md](PRIVACY.md). Questions: <https://github.com/VeigaPunk/ds4cc-marketplace/issues>
