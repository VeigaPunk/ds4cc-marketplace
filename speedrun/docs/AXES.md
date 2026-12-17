# Axes map — speedrun standard metrics & category variants (eurekabutwwkd)

Goal: give the ds4cc Token Speedrun board **good standard metrics and variants of the
categories** without regressing existing run panels or inventing numbers, while letting
new categories/variants be created, updated and validated without renderer code changes.

Provider wildcard rule: the taxonomy and metric vocabulary are a provider-agnostic
reference prototype (`provider: *`). Do **not** name providers (vendor, product, plan
or subscription brand) in category variants, labels, descriptions, meter kinds or metric
definitions — the existing run records stay untouched as the evidence, and observers
judge each sub on its own merit.

Qualification rule: a run qualifies only when its subscription was **granted by the
platform itself — not gifted** (platform entitlement with evidence; token abuse by
incompetents — borrowed/shared credentials, cracked keys, pooled seats, billing bypass —
disqualifies).

Method (eurekabutwwkd + godspeed): map axes from inference first, probe each axis
empirically against the real run JSON / renderer / tests, compare against how widely
regarded video-game speedrun platforms (speedrun.com, LiveSplit, splits.io, category
extension communities) structure categories and validation, then freeze a contract and
implement one slice at a time with structural verification gates.

Status legend: `[INFERENCE]` = hypothesis only; `[MEASURED]` = verified against repo
artifacts with counts/paths; `[DECIDED]` = frozen in the contract.

## Inference-mapped axes (A01–A16)

| ID | Axis | Inference hypothesis | Empirical probe |
|---|---|---|---|
| A01 | Data corpus completeness | 9 run JSONs + manifest; required top-level keys complete, metric bags heterogeneous | Count top-level and `metrics` key coverage across all runs; list missing/outlier values |
| A02 | Category taxonomy & variants | Six categories (`seed`, `oneshot`, `fleet`, `avalanche`, `debate`, `company`) mix run shape and campaign; variants need explicit slugs, provider-agnostic | List every run's category + evidence; propose variant slugs/labels/descriptions and verify uniqueness/coverage; no provider names |
| A03 | Budget / cost basis | `budget_usd` is null for plan/subscription runs, 0 for free tier; comparable cost needs a `cost_basis` enum | Probe `budget_usd`, `paid`, `not_a_grant`, `product`, `budget_note` per run; confirm no invented plan prices |
| A04 | Wall clock | Free-text `duration` hides different clocks: declared window, goal clock, session elapsed, measured close, never-started, live/announced | Reconcile `duration`, `duration_hours`, `burn_clock`, `pace`, `elapsed_min_*`, `outcome`; flag any internal clock discrepancy |
| A05 | Mode & parallelism | `metrics.mode` / `parallelization` are prose; standard mode class + numeric parallel units (agents/L1/seats) can be normalized with null policy | Extract mode/parallel fields per run; verify units and missing cases |
| A06 | Meter & burn | Meters vary by plan shape (weekly quota, monthly included, weekly credits, USD budget, free quota); standard meter kind + percent + window must stay generic | Map `meter`, `plan_type`, `meter_label`, `used_percent`/`tp_weekly_pct`, `window_minutes` per run without brand names in new vocabulary |
| A07 | Value / yield | Headline value mixes API savings (measured vs extrapolated), claim-ready expected USD, tokens counted, $0 spent; must label `value_kind` and honesty basis | Probe `total_saved`, `claim_ready_expected_usd`, `tokens_total/tokens_counted`, `spent_usd`; decide honest value semantics |
| A08 | Board renderer integration | `renderBoard` + `clockCell`/`budgetCell` are ad hoc; detail panels read raw `metrics` and must not break | Audit `speedrun/main.js`, `index.html`, `style.css`: DOM ids, helper call sites, responsive table constraints |
| A09 | Category filter / deep-link UX | Static page, no framework; filter chips can reuse existing site patterns and `location.hash` deep links | Inspect site filter/chip conventions and speedrun JS boot sequence; define stable DOM ids/classes |
| A10 | Test & verification harness | Python unittest + HTMLParser exists; no speedrun tests yet; CI runs selected tests | Audit `tests/*.py` and workflows; design deterministic taxonomy/standard-metrics/HTML/JS contract tests |
| A11 | Docs & showcase conventions | README, CHANGELOG, meta/OG copy, docs/ all need to stay truthful; stale run counts exist | Grep stale counts/claims; identify exact docs to update and where the metrics contract belongs |
| A12 | Edge cases & honesty | `announced`/`live` runs lack clocks/meters; free tier is `budget_usd: 0`; superseded run is $0/0h; nulls must render as `—` not fake numbers | Enumerate edge-case runs and expected standard cells; verify no fabricated values / extrapolations labeled |
| A13 | Static deploy & performance | GitHub Pages serves static files; no build step; JS module loads JSON with `cache: no-store` | Verify HTML/CSS/JS weight, paths, canonical/OG URLs, and workflow steps unaffected |
| A14 | Recursive improvement loop | A quality-axis rubric + second-round mutations can expand/extend the showcase without harming existing UI | Define objective axes/weights, probe candidate improvement mutations, propose ledger format |
| A15 | Cross-category comparability | One flat score across categories is misleading; standard metrics should compare within category and show variant context; provider remains a wildcard | Probe which fields are comparable across runs and which need category-specific notes |
| A16 | Eurekabutwwkd gates | Data-first skeleton → overfit one run → regularize → tune last → structural gates; current speedrun lacks explicit gates | Map each eurekabutwwkd principle to a concrete command/test/fixture for this task |

## Recon evidence log

Empirical recon was executed read-only across 16 axes (A01–A16), plus 8 platform
research lanes (P01–P08). Measured highlights:

| Axis | Evidence [MEASURED] | Decision [DECIDED] |
|---|---|---|
| A01 | 9 run JSONs, 0 duplicate ids, 0 missing manifest paths; top-level union 42 keys, 18 covered 9/9; metrics union 135 keys (mode/outcome/parallelization 9/9, 108 single-run keys) | Freeze corpus counts; standard_metrics added to every run; raw metrics untouched |
| A02 | Categories: fleet 3, oneshot 2, seed/avalanche/debate/company 1 each; no variant fields today | 6 stable categories, 8 provider-agnostic variants (kebab-case), global slug uniqueness, explicit lifecycle fields |
| A03 | budget_usd: 3 positive (200/99/300), 2 zero (free), 4 null (paid plan price unknown); `paid` 7 true / 2 false; `not_a_grant` 9 true; no fake plan prices | cost_basis enum: prepaid-subscription-fee (2), usd-api-cap (1), paid-plan-price-unknown (4), free-tier (2); unknown price stays null |
| A04 | Clock fields heterogeneous: duration_hours 1/9, burn_clock 1/9, goal_clock 1/9; one oneshot shows 1.02h goal clock vs 8.72h snapshot span (curve supports ~1h); measured close 26.09h vs projected 48h | Primary wall_clock_hours + clock_basis enum; null together; live/announced null; extrapolations stay out of headline clock |
| A05 | mode/parallelization prose differs across all runs; countable units exist for 7/9 | mode enum agent/debate/company; parallel_units + label enum concurrent-agents/peers/l1-seats/satellites; null for prose-only |
| A06 | meter top-level 6/9, used_percent 6/9, window_minutes 3/9 (2 numeric, 1 explicit null) | meter_kind enum (6 values), meter_used_percent 0–100 nullable, meter_window_minutes only explicit positive values; never infer 10080 |
| A07 | total_saved only 1 run (measured at-close 1515 / latest probe 3570 / extrapolated complete-burn 4519); expected claim 5000 & 16183; tokens 2 runs; spent 2 runs (cost not value) | value_usd + value_kind enum measured-savings/extrapolated-savings/expected-claim; headline prefers measured; null pair policy |
| A08 | main.js 545 lines, index.html 250, style.css 276; board 8 static columns + 8 tds; budgetCell renders null as paid and 0 as "$0 paid"; clockCell hides measured close | Extract pure helpers to board.js; 11-column standard board; category cell carries variant subline; existing panels preserved |
| A09 | No hash handling today; site uses role=group chips, aria-pressed, URLSearchParams + history.replaceState | Dynamic filter chips from taxonomy, `#board?category=…&variant=…` deep links, empty state, aria-live status |
| A10 | 5 test files, 40 tests, 0 speedrun tests; 4 pre-existing unrelated failures; CI runs only selected modules | New deterministic `tests/test_speedrun_board.py` + validator script; wire named module into Pages/validate workflows |
| A11 | README/index meta say "Eight runs + one announced" (actual 9); index.html mislabels $4,519 as API @ close; docs contract absent | Truthful docs, frozen METRICS.md, CHANGELOG entry; correct copy; no provider names in new vocabulary |
| A12 | live/announced lack clock/meter; free-tier 0; superseded run 0.25h/$0/0%; xai 0% is valid zero | Null renders as `—`; 0 renders as real `$0`/`0%`; unknown price labelled "price n/a"; no fabricated numbers |
| A13 | 12 boot requests, 345 KB JSON, 0 external requests, static ES module, GitHub Pages uploads repo; no build step | No dependencies; taxonomy one extra small JSON fetch; keep cache no-store and relative paths |
| A14 | Quality rubric baseline 39.2/100 (honesty 20, completeness 15, consistency 15, compat 15, UX 15, tests 12, docs 8) | Implement in order: contract→data→renderer→filters→docs/tests; second-round review pass |
| A15 | Flat cross-category ranking misleading; fleet has 3 rows, others 1–2; superseded $0 row not comparable | Board keeps manifest order (no fake ranking), category+variant filters, per-cell basis labels, comparability notes |
| A16 | No speedrun tests/gates; main.js near 600-line budget; known honesty bugs | Validator + unittest + node check + browser smoke, one-case fixture before full board |

### Platform recon (video-game speedrun platforms, P01–P08) [CITED]

Sources incl. speedrun.com support/API docs, LiveSplit/livesplit-core, splits.io schema,
community category-extension policies. Key takeaways adopted:

- Hierarchy: **Category (goal / what) → Variant (ruleset / how) → annotations**; keep
  categories/variants descriptive, put meter/cost/parallel facts in standard metrics
  (annotations), not new categories. (P01, P02, P04)
- **Archive, never delete**: immutable slugs, `status` (`active`/`proposed`/`deprecated`),
  `order`, `aliases`, `replaced_by`, deprecation date/reason; aliases resolve deep links;
  changes go through JSON + review + CI, never code edits. (P04, P06)
- **Validation gates**: schema/types, global uniqueness across slugs+aliases, referential
  integrity (run ↔ variant, each run in exactly one variant), active variant needs ≥1 run,
  proposed has 0, deprecation metadata, provider-wildcard lint, deterministic typed errors.
  (P05, P06, P07)
- **Honesty/null semantics**: recompute/derive rather than trusting hand totals; null is
  not zero; measured vs extrapolated vs expected explicitly labelled; ties/order not
  overclaimed; obsolete runs stay visible in history. (P02, P05, P07)
- **Data-driven UI**: chips/options generated from taxonomy JSON at runtime, hash deep
  links resolving aliases, unknown hash falls back cleanly, no hardcoded category lists in
  JS. (P03, P06, P08)
- **Anti-patterns avoided**: opaque IDs, freeform-only rules, category explosion, flat
  cross-category ranking, retroactive disappearance of runs, provider-named vocabulary,
  external dependencies. (P04, P08)

## Decisions (frozen contract — see docs/METRICS.md)

- Taxonomy file `speedrun/data/categories.json` (`schema: speedrun.categories/1`,
  `provider: "*"`, qualification rule, 6 categories, 8 variants with lifecycle metadata);
  manifest points at it via `taxonomy` and repeats the qualification rule in `rules`.
- `standard_metrics` object on every run with 17 exact fields; enums and null pairs per
  schema; qualification gate: platform-granted subscriptions only (`subscription_granted:
  true` + `subscription_grant_source: "platform"`), never gifted; existing pre-rule
  evidence runs are explicitly flagged `legacy_pre_grant_rule: true` with truthful
  `self-paid`/`none` sources and cannot claim platform grants (`not_a_grant: true`
  contradiction rejected).
- API run ceiling (`manifest.limits.api_run_ceiling_usd = 200`): highest monthly OAuth
  tier offered by frontier labs at 2026-12-16 (Anthropic Ultra $200/mo; Moonshot Kimi
  Ultra $199/mo). `usd-api-cap` runs above the ceiling are rejected unless explicitly
  flagged top-level `legacy_over_ceiling: true` (pre-ceiling evidence only).
- Board shows standard metrics columns: Budget, Clock, Mode, Parallel, Meter, Value,
  Status, with category+variant; dynamic filters + taxonomy/qualification panel; pure
  helpers in `speedrun/board.js`; existing panels untouched.
- Validation gates: `speedrun/scripts/validate_board.py`, `tests/test_speedrun_board.py`,
  CI wiring, node syntax/pure-helper checks, browser smoke on built page.
- Review fixes folded in: exact `$200` API ceiling enforcement; positive budget for
  prepaid/API cost bases; active-only category+variant references and zero-run
  proposed/deprecated entries; manifest featured/live ids + qualification consistency;
  compound provider-token lint; invariant-based tests + headless DOM smoke; escaped
  existing-panel interpolations and allowlisted hrefs. Contract: `docs/METRICS.md`.

## Round 2 — page adaptation of report & rubric (R01–R06)

Method: port the reference report/rubric engine to a pure browser module, render both
panels from live JSON, expose taxonomy lifecycle/counts, and gate changes with the
rubric. Measured evidence below was produced on 2026-12-16 against the 9-run dataset.

### Axes table (R01–R06)

| ID | Axis | What was checked | Evidence [MEASURED] | Decision [DECIDED] |
|---|---|---|---|---|
| R01 | Report parity & dataset coverage | `speedrun-reference report` vs pure `speedrun/report.js::buildReport` | 9 runs, 6/6 categories covered, 8/8 variants covered, 9/9 runs with `standard_metrics`; status 7 closed / 1 live / 1 announced; qualification platform-granted 0 / legacy pre-grant 9 / self-paid 7 / none 2 / gifted 0 / invalid 0; API ceiling `200` with within 0 / legacy_over 1 / over_unflagged 0 | Port `build_report` into `report.js`; render `#metrics-report` dataset cards, qualification, ceiling, status/budget/value lists and 17-field coverage bars |
| R02 | Comparability & no flat ranking | `comparability` shape and notes across categories/variants | `comparability.flat_cross_category_ranking: false`; per-category notes keyed by run/variant counts; no cross-category ranking emitted | Comparability block (`data-flat-ranking="false"`) with note and per-category notes; comparisons scoped to category/variant |
| R03 | Rubric parity, axes & weights | `speedrun-reference experiment score` vs `scoreDataset` | 7 axes: honesty 100, completeness 75.58, consistency 100, compatibility 85, ux 100, tests 88.89, docs 75; total **90.75**; weights 20/15/15/15/15/12/8 (sum 100) | Port `score_dataset` into `report.js`; `DEFAULT_WEIGHTS`/`AXIS_LABELS`/`AXIS_DESCRIPTIONS`; render `#rubric` total and 7 axis rows with bars |
| R04 | Recursive-improvement gate | `gateCandidate(before, after)` strict-improvement + blocking-errors rule | Baseline 39.2 → current 90.75; promote only when `after.total > before.total` strictly and `after.errors` is not blocking (number > 0, non-empty array, or `true`) | Gate implemented in `report.js`; rubric gate note carries `data-baseline="39.2"` and the recorded baseline → current total |
| R05 | Taxonomy panel lifecycle & variant counts | `renderTaxonomy(taxonomy, manifest, runs)` against 6 categories / 8 variants | All 6 categories and 8 variants ordered by `order` with run counts (`data-variant-count`) and status badges for non-active (`proposed`/`deprecated`) entries; qualification block, `data-legacy-count` note, `.taxonomy-grid`, `.taxonomy-category[data-category]` retained | Extend taxonomy panel to show every category/variant with count + `span.taxonomy-badge[data-status]`; no hardcoded counts |
| R06 | Tests, docs & delivery | Node checks, harness invariants, DOM smoke, docs assertions | `node --check` on `report.js`/`report-ui.js`; harness verifies exports, fixtures, scoring properties, gate, actual-dataset invariants; DOM smoke checks 17 coverage rows, `$200` ceiling, 7 rubric axes, 39.2 baseline; docs updated | `tests/test_speedrun_board.py`, `docs/METRICS.md` §7, `README.md`, `docs/AXES.md`, `CHANGELOG.md` |

### Measured evidence summary (2026-12-16) [MEASURED]

| Evidence | Value |
|---|---|
| Dataset | 9 runs; status 7 closed / 1 live / 1 announced |
| Coverage | 6/6 categories, 8/8 variants, 9/9 runs with `standard_metrics` |
| Qualification | platform-granted 0 / legacy pre-grant 9 / self-paid 7 / none 2 / gifted 0 / invalid 0 |
| API ceiling | `200`; within 0 / legacy_over 1 / over_unflagged 0 |
| Rubric axes | honesty 100, completeness 75.58, consistency 100, compatibility 85, ux 100, tests 88.89, docs 75 |
| Rubric total | 90.75 (recorded baseline 39.2) |

### Decisions (Round 2)

- Pure `speedrun/report.js` exports `STANDARD_METRIC_FIELDS`, `METRIC_FIELD_LABELS`,
  `DEFAULT_WEIGHTS`, `AXIS_LABELS`, `AXIS_DESCRIPTIONS`, `buildReport`, `scoreDataset`,
  `gateCandidate`; exact parity with `speedrun-reference` report/experiment on the
  current 9-run dataset.
- `#metrics-report` and `#rubric` panels rendered by `speedrun/report-ui.js`
  (`renderReportPanel` / `renderRubricPanel`) from runtime JSON; all strings escaped;
  no provider names in new vocabulary, report notes or UI copy (existing run provider
  fields stay untouched as evidence).
- 7 rubric axes with weights 20/15/15/15/15/12/8; baseline 39.2 → current 90.75; promote
  only when total strictly improves with no blocking errors.
- No flat cross-category ranking; per-category comparability notes.
- Taxonomy panel shows variant run counts plus active/proposed/deprecated status badges.
- Tests extended with Node syntax/harness checks, actual-dataset invariants and DOM smoke.
