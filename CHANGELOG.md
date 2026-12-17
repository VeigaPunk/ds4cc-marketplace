# Changelog

## Unreleased

### Added
- **Speedrun standard metrics & category variants (2026-12-16):** the Token Speedrun board now ships a provider-agnostic `standard_metrics` contract (17 exact fields, null/honesty pairs, platform-grant qualification, `$200/month` API-run ceiling with pre-ceiling `legacy_over_ceiling` flag) and a dynamic category/variant taxonomy (`data/categories.json`: 6 categories, 8 variants, `active`/`proposed`/`deprecated` lifecycle and aliases). Adds `speedrun/scripts/validate_board.py`, `tests/test_speedrun_board.py`, runtime taxonomy/filter board UI, docs and CI validation. New taxonomy and metric vocabulary never name providers; existing run `provider`/`product` fields remain untouched as evidence.
- **Speedrun update (2026-12-16):** the speedrun page announces the first grant to the Allience Frontier from AMR [Open Design, Maven], with the Open Design link using the affiliate URL, the referral perk info circle, and the referral disclosure.
- **English / 中文 (homepage):** a language switch in the nav, beside rinnegan, shows the homepage in Simplified Chinese — the catalog cards in both rinnegan modes, the page title and description included. `?lang=zh-CN` links straight to it; choosing English drops the parameter, and nothing is stored. The Chinese text lives in `locales/zh-CN.json` (175 entries, each paired with its English original) and is fetched only when Chinese is chosen; edited English text stays English until its entry is updated. Commands, code, the install terminal and plugin names stay English. `scripts/check-locale.mjs` lists homepage text the locale does not cover.
- **rosebutton (tab):** [ds4cc.com/rosebutton](https://ds4cc.com/rosebutton/) forwards to the rosebutton input inspector at [rosebutton.ds4cc.com](https://rosebutton.ds4cc.com/), hosted on Cloudflare from the private repo VeigaPunk/rosebutton-site. Nav + footer link and a sitemap entry; not a catalog plugin.
- **Alliance frontier tools (OS tuning):** `allience-frontier-transcription` (AFT) and `allience-frontier-free-tts` join `#os-tuning` and the `os-tuning` catalog filter. Both also ship as standalone Rinnegan-wall records with copy-only install commands admitted by `rinnegan/policy.js`. They are local Omarchy/Linux tools, not Quattro bar packages, so the cards use clone/install commands rather than `omarchy plugin add`.
- **allience-frontier-dlp (OS tuning):** `afd`, the reverse of AFT — records what any application plays on PipeWire/PulseAudio, losslessly, keeping its real channel layout (stereo, 5.1, 7.1), with silence trimmed and a per-channel JSON manifest. Joins `#os-tuning` and ships as a standalone Rinnegan-wall record with a copy-only clone/install command admitted by `rinnegan/policy.js`. A local Linux tool, not a Quattro bar package.
- **omarchy-postits (OS tuning):** three local post-it widgets for the Omarchy Waybar in one repo — `gkeep` (notes), `eureka` (a new note becomes an idea that runs headless in OMP after the next reboot) and `eurekabutwwkd` (Klein Blue; receives each run's exported session link). Joins `#os-tuning` and the `os-tuning` catalog filter, and ships as a standalone Rinnegan-wall record with a copy-only clone/install command admitted by `rinnegan/policy.js`. Tested on pre-Quattro Omarchy (3.8.3, Waybar) only; it is a Waybar install, not a Quattro bar package, so the card uses clone + `install.sh` rather than `omarchy plugin add`.
- **eurekabutwwkd (skills):** a data-first skill for ML experiments, data pipelines, and reproducible workflows — inspect the real artifacts, prove one case end to end, then generalize and tune. Rinnegan-wall record only (`cat: skills`, copy-only clone into `$HOME/.agents/skills/eurekabutwwkd`, `/skill:eurekabutwwkd`), admitted by `rinnegan/policy.js`. Not a catalog plugin, not in the Kimi bundle, and normal mode is unchanged.

### Changed
- **eurekabutwwkd skill rewritten (2026-12-13):** the Rinnegan card's copy-only clone now installs the ten Core Principles as the whole skill body; the separate handoff section and the "apply in order" preamble are gone. The card, its command and `rinnegan/policy.js` are unchanged.
- **Rinnegan drops Grok Build and cursor-agent (2026-11-29):** rinnegan mode hides the "Non-CLI Grok chat fallback" hero button and swaps the plugin filter hint so it no longer suggests `grok`; omp stays the only CLI substrate shown there. Normal mode is unchanged.
- **Rinnegan hides the Rust validator (2026-11-29):** rinnegan mode drops the `#validator` section, its nav link, the `rust-validated` badge and the catalog blurb's validator claim. Normal mode is unchanged.
- **Rinnegan wall trimmed (2026-11-29):** `punk-records-brain`, `sekhmet` and `xbrd-gdsp-fknpft` leave the rinnegan wall (normal mode keeps them), and the now-empty `swarm` chip is hidden there. The seasonal `pubstomper` card is retired from `rinnegan/catalog.js` and `policy.js`. The two APK cards (`minerva-app`, `search-apk`) swap the copied `curl` command for a one-click **DOWNLOAD APK** link to the latest GitHub release asset.
- **Open Design referral (2026-12-15):** the Open Design link now uses the affiliate URL and carries a hover/focus info circle explaining the perk — a free usage reset on any subscription when you join through it. It shows in both modes: on the rinnegan `#providers` link and on a new Open Design card in `#referrals` (now a 2×2 grid), with the footer disclosure visible in both.
- **Providers trimmed (2026-11-29):** the rinnegan `#providers` section is now two plain links — Open Design (referral, disclosed) and OpenCode Go. Mistral, the speed table and the $10 usage chart are gone, along with their CSS.
- **Rinnegan drops XBGST and the ds4cc card (2026-11-29):** rinnegan mode hides the `xbgst` nav link, the hero XBGST one-liner and button, `#ship-ready`, and the XBGST footer links; the omp card no longer mentions XBGST. The `ds4cc` meta-plugin card leaves the rinnegan wall (normal mode keeps it).
- **Rinnegan update (2026-11-29):** the wall gains four repos — **godspeed-directive** (replaces `godspeed-core` in rinnegan mode; `godspeed-core` stays in the normal catalog), **tower-mode**, **minerva-app** and **search-apk** (new `android` chip) — each admitted by `rinnegan/policy.js` with a copy-only action. Rinnegan mode swaps `#modelstudio` and `#referrals` for a new `#providers` section: Open Design (referral, disclosed), OpenCode Go and Mistral, with two reference footnotes — measured DeepSeek V4.1 Flash speed per provider, and a bar chart of the DeepSeek V4.1 Flash usage each provider includes per $10 of plan price. Rinnegan nav adds `providers`, `xsnap` and `xsnapshot`. The OpenCode referral code is gone everywhere (the promo ended); the normal-mode card links to `opencode.ai/go`.

- **omarchy-usage page synced to omarchy-usage-tray 1.10.0:** 14 providers (adds Anthropic, Cursor Included/Auto/API, Devin ×2, Google, Z.ai, OpenCode Go, Command Code, Charm Hyper, Inception), a "How it works" section (`omp usage --json` probes → 5-minute Quattro service or systemd timer → `~/.cache/ai-usage/status.json` → cache-only render), provider roster config, and the real chip shape. The advertised `curl … install.sh | bash` one-liner was dead (upstream `install.sh` now refuses to run outside a clone); the page, homepage card, and catalog record now use `omarchy plugin add … --enable`, with clone + `./install.sh` for Waybar. Dropped the 404 `docs/identity-swap.md` link.

- **Rinnegan wall is omp-only:** the standalone CLI cards (`the-leanbuilder`, `b00mr-install`, `z00mr-install`) are off the rinnegan catalog; the wall entries are now **omp** (Oh My Pi, `curl -fsSL https://omp.sh/install | sh`, authority `github.com/can1357/oh-my-pi`) plus **pubstomper** (Thursday Arena solver, repo kind, `git clone` bootstrap — admitted 2026-09-17 in 542c57c). `rinnegan/policy.js` admits exactly those two records and fails closed on anything else. Rinnegan mode also hides `05 Optional ChatGPT companion` (`#app`) and `04 Install — Few Good CLIs™` (`#install`); normal mode is unchanged.

- **Rinnegan CLI story is SS+ and omp-only:** rinnegan mode now presents omp as the SS+ tier above the Few Good CLIs™ family — new `#ss-plus` section ("SS+ CLI, and it keeps getting better, everyday.") with the Rust-gate substantiator (omp is the only substrate whose `omp-native-v1` handoff the Pareto judge validates; every other CLI is contract-shape-only) and a five-bullet "How UFO runs on omp — natively, not adapted" brief. Hero badges drop the stale counts and gain `SS+ CLI — omp`; the tagline swaps the family sentence for the SS+ sentence; `#plugins` heading reads "curated plugins + the SS+ CLI"; nav loses the dead `#demo`/`#install`/`#app` anchors; the Kimi/OpenCode referral cards and the footer's five-host endpoints hide, replaced by `omp · SS+ CLI · omp.sh/install`. Family-trajectory line: members join the wall as they earn proper support — admission is a record, not a promise. All additions are gated by `data-rinnegan-only` / `.few-good-clis`; normal mode is byte-stable; `rinnegan/catalog.js` and `rinnegan/policy.js` are untouched.

- **UFO Sighting takes the Agent Pip slot (03):** the section now presents the live L1 wall — a dedicated terminal on tmux `ufo_sighting:1`, one registered and titled pane per active UFO-FSD mission, responsive grid (3×5, cap 15), twin cap at one depth-1 sibling L1, display/registration state only. Marked WIP; releases with the `/ufo` skill under FSD. Nav anchor `agent-pip` → `ufo sighting`. Agent Pip disclaimers in GROK_PASTE.md / HIGHLIGHTS.md / ds4cc-docs remain accurate (still not a marketplace plugin).


- **PATH `xask` ChatGPT default** is sekhmet / `codex-titanium` / `service_tier=fast` (`gpt-5.3-codex-spark`). Bare `xask cdx` auto-sparks. Opt-in stock remains `--substrate stock` / `--gpt55` / `--model-id`. Daybreak and `gpt-5.4-mini` still reject `fast`.

- **kimi.ai TLD:** family adapter default is now `https://www.kimi.ai/` (`kimiraikkoner` / marketplace `the-kimiraikoner`, plus `musketeer-chrome` landing tab). Allowlist is `kimi.ai` (canonical), `kimi.com` (legacy signed-in tabs), and `moonshot.cn`. Spoof hosts such as `kimi.ai.evil.example` stay rejected.

### Added

- **gkeep (OS tuning):** local post-it notes for the Omarchy bar now have a page at [ds4cc.com/gkeep](https://ds4cc.com/gkeep/), a card in `#os-tuning` (section retitled "OS tuning — Omarchy bar"), a nav and footer link, a sitemap entry, and an `os-tuning` catalog record (`kind: "page"`, so plugin counts and catalog drift tests are unchanged). Source of truth stays [`VeigaPunk/gkeep`](https://github.com/VeigaPunk/gkeep).

- **mise killed** as Node manager (`docs/ANTI-PATTERNS.md` + `bloat.html`): polyglot PATH occupancy / shim religion. Substitute: **fnm** (praise **multishell**: `fnm env` / `fnm exec`).

- **omegaG standalone path** on the domain: [`ds4cc.com/omegag/`](https://ds4cc.com/omegag/) — full product site (controller mapper, formerly DS4CC), nav + footer + research-note card. Mirrors `vgpnk-holdings-llc/omegaG` `website/`. Also live on [Vercel](https://omegag.vercel.app/) and [GitHub Pages](https://veigapunk.github.io/omegag-site/).

- **§ Referrals** (`#referrals` on ds4cc.com): first-class referral section with Model Studio/Alibaba **featured** (`A927SY`), plus Kimi + OpenCode cards; nav + footer link into it; disclosures keep `sponsored nofollow`.
- **§ Model Studio public-good** (`#modelstudio` on ds4cc.com): Singapore console + OpenAI-compat notes + benefits referral `A927SY` (sponsored/nofollow), framed as shared agent-stack wiring rather than a product pitch.
- Footer referral disclosure for [Alibaba Cloud benefits campaign](https://www.alibabacloud.com/campaign/benefits?referral_code=A927SY) (`referral_code=A927SY`), same sponsored/nofollow pattern as Kimi and OpenCode.

- Literary frame on bloat: Fonseca / DFW *The Suffering Channel* → Nous×Honcho as copromancy collab.

- **Copromancy** (real term) genre label on `bloat.html` + ANTI-PATTERNS for memorymancer stacks.

- **OpenClaw** hard-no + **Hermes unsalvageable** (~$200 DigitalOcean salvage failed) on `bloat.html` + ANTI-PATTERNS.

- **`docs/MCP-STANCE.md`**: operator SSoT — **Exa is the only MCP that proved its worth**; other general web MCPs treated as bloat/lag/snake oil until proven; research → Exa, live UI → burner Chrome agent-browser. Wired into README, GROK_PASTE, and grok-cli-config comments.
- **`docs/ANTI-PATTERNS.md`**: dual of curation — explicit *what not to use* with status/why/use-instead/reopen. Flagship entry: **Honcho** (killed as stack memory; SQLite instead), plus MCP zoo, TinyFish-as-research, general-purpose/explore, client-side capability patching. Linked from CURATION, README, GROK_PASTE.
- **Exa separate tab** `exa.html` — product praise, **not** Titanium MCP. Hero: Titanium = no MCP.
- **Bloat tab** `bloat.html` — Honcho (worst suck), Hermes/Nous (emoji bloatware, Workspace keys, duo-queue memory, gsync/rclone sludge).
- ANTI-PATTERNS + GROK_PASTE aligned: L3 no MCP; Hermes/Honcho kills.

## 0.3.0 — 2026-07-23

### Changed

- Renamed the network auditor plugin to `the-netsshark` across catalogs, website copy, docs, and tests.
- Removed legacy Crush catalog support and refreshed the public docs for Grok Build, Codex, Kimi Code CLI, and OpenCode.
- Bumped the `ds4cc` meta-plugin to `0.3.0` and refreshed the published marketplace catalogs.
