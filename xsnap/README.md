# xsnap for Claude

[xsnap](https://xsnap.app) keeps a frozen, searchable copy of your X (Twitter) posts. This plugin lets
Claude search your copy and, if you allow it, edit your notes and profile there. It never posts to X.

Independent project. Not affiliated with X.

## Install

```
/plugin marketplace add VeigaPunk/ds4cc-marketplace
/plugin install xsnap@ds4cc
```

Then run `/mcp`, choose `xsnap` and sign in with your X account. Pick **View**, or **View and edit**.

You need a published snapshot. If you have none, make one at [xsnap.app](https://xsnap.app/app/) first: it
is free and starts from the archive that X lets you download.

## Examples

- "What did I post about local models last year? Link the three most liked."
- "Show the whole thread around my post on the moonshot idea."
- "Which accounts do I mention most?"
- "Add a note to that post saying the plan changed in March." (needs **View and edit**)
- "Search @veigapunk's xsnap for 'evals'." (a public snapshot, no sign-in)

## What it connects to

| Part | Reaches | Does |
| --- | --- | --- |
| The `xsnap` MCP server | `https://xsnap.app/api/mcp`, signed in | `get_profile`, `search_posts`, `get_post`, `get_thread`, `get_stats`, `list_snapshots` read your own snapshot. `save_note`, `remove_note`, `update_profile`, `keep_snapshot` change it |
| The `xsnap` skill | `https://xsnap.app/api/public/…`, no sign-in | reads a snapshot that anyone has published |

- A signed-in tool only reaches your own snapshot. No tool takes a handle.
- An edit shows on your public page at once. Publishing and unpublishing stay in the studio.
- A snapshot is frozen: posts newer than its `capturedAt` are not in it.

See or end Claude's access at [xsnap.app/oauth/agents](https://xsnap.app/oauth/agents).

MIT. See [PRIVACY.md](PRIVACY.md). Questions: <https://github.com/VeigaPunk/ds4cc-marketplace/issues>
