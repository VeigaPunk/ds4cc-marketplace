# Speedrun standard metrics, category variants & validation contract (frozen 2026-12-16)

Provider wildcard: `provider: "*"`. The taxonomy and metric vocabulary are provider-agnostic;
they never name a vendor, product, plan or subscription brand. Existing run records stay
untouched as evidence; observers judge each sub on its own merit.

## 1. Qualification rule (non-negotiable)

To **qualify**, a run must have been **granted the subscription** it burns **by the
platform itself — not gifted**. A qualified run carries `subscription_granted: true` and
`subscription_grant_source: "platform"`, and must not contradict `not_a_grant: true`.
Gifted subscriptions (`subscription_grant_source: "gifted"`) are always rejected; token
abuse by incompetents — borrowed or shared credentials, cracked keys, pooled seats,
billing bypass, or burning quota without a platform-granted subscription — never
qualifies.

**Canonical rule text:** the rule is frozen and compared after whitespace normalization
(`" ".join(text.split())`) against exactly:

`A run qualifies only when its subscription was granted by the platform itself — not gifted, borrowed, shared, or token-abused.`

`taxonomy.qualification`, `manifest.rules.qualification` and top-level
`manifest.qualification` (when present) must normalize to this exact sentence; reversed,
weakened or paraphrased rule text is rejected by the ds4cc validator, the reference
Python validator and the Rust taxonomy/experiment checks. When present, top-level
`manifest.provider` must equal the wildcard `"*"`. On the ds4cc dataset the rubric total
remains **90.75** with the same 7 axes (completeness requires `manifest.qualification`
present AND normalized-equal to taxonomy qualification; absent still earns 0).

Pre-rule evidence runs already on the board before this rule remain visible only when
explicitly flagged top-level `legacy_pre_grant_rule: true`, with
`subscription_granted: false` and source `self-paid` (paid by the operator) or `none`
(free tier). They are reference evidence and do not claim platform-granted
qualification. A run without `legacy_pre_grant_rule` must be platform-qualified.

## 2. API run ceiling

API runs (`cost_basis: "usd-api-cap"`) have a hard ceiling anchored to the **highest
monthly OAuth subscription tier currently offered by the frontier labs**: `$200/month`
as of 2026-12-16 — Anthropic Ultra at `$200/mo` and Moonshot Kimi Ultra at `$199/mo`
(higher of the two). The ceiling lives in `data/manifest.json` at
`limits.api_run_ceiling_usd` (`200`, enforced exactly — any other value is rejected)
with `limits.api_run_ceiling_basis`. A `usd-api-cap` run above the ceiling is rejected
unless it is pre-ceiling evidence explicitly flagged top-level `legacy_over_ceiling: true`
(never set on in-ceiling or non-API runs).

## 3. Standard metrics contract

Every run JSON carries `category`, `category_variant` (matching `data/categories.json`)
and a `standard_metrics` object with these exact 17 keys:

| Field | Type | Null | Meaning |
|---|---|---|---|
| `cost_basis` | enum | no | `prepaid-subscription-fee`, `usd-api-cap`, `paid-plan-price-unknown`, `free-tier`. |
| `budget_usd` | number ≥ 0 \| null | yes | Declared USD budget or paid price; `null` when a paid plan price is unknown; `0` only for a free tier; `prepaid-subscription-fee` and `usd-api-cap` require a positive number (> 0). Mirrors top-level `budget_usd`. |
| `wall_clock_hours` | number ≥ 0 \| null | yes | Normalized operational wall clock in hours. |
| `clock_basis` | enum \| null | yes | `declared-window`, `goal-clock`, `session-elapsed`, `measured-at-close`, `self-reported-estimate`. Null iff `wall_clock_hours` is null. |
| `mode` | enum | no | `agent`, `debate`, `company`. Execution mode class, independent of category. |
| `parallelization` | string | no | Short provider-agnostic descriptor of parallel shape. |
| `parallel_units` | number > 0 \| null | yes | Countable parallel units when defensible. |
| `parallel_unit_label` | enum \| null | yes | `concurrent-agents`, `peers`, `l1-seats`, `satellites`. Null iff `parallel_units` is null. |
| `meter_kind` | enum \| null | yes | `subscription-burn`, `weekly-quota`, `monthly-included`, `weekly-credits`, `api-budget`, `free-quota`. |
| `meter_used_percent` | number 0–100 \| null | yes | Metered quota consumed. Non-null implies `meter_kind` non-null. |
| `meter_window_minutes` | number > 0 \| null | yes | Meter window length in minutes only when explicitly stated. |
| `tokens_total` | number ≥ 0 \| null | yes | Tokens counted/consumed when reported. |
| `value_usd` | number ≥ 0 \| null | yes | Headline value in USD; non-null implies `value_kind` non-null. |
| `value_kind` | enum \| null | yes | `measured-savings`, `extrapolated-savings`, `expected-claim`. |
| `subscription_granted` | boolean | no | `true` only for a platform grant; `false` for legacy pre-rule evidence (self-paid / free tier). |
| `subscription_grant_source` | enum | no | `platform`, `self-paid`, `gifted`, `none`. Only `platform` (with `subscription_granted: true`) qualifies; `gifted` is always rejected. |
| `status` | enum | no | `closed`, `live`, `announced`; mirrors top-level `status`. |

Null & honesty policy:

- Unknown/not applicable is JSON `null` — never a fabricated `0`, `?` or prose.
- Zero is only a real measured zero (free-tier budget, $0 API spend, 0% meter).
- Extrapolated/expected values carry their `value_kind`/`clock_basis` label; the headline
  `value_usd` prefers measured savings (`measured-savings`) over extrapolations.
- `cost_basis: "free-tier"` requires `budget_usd == 0`; `paid-plan-price-unknown` requires
  `budget_usd == null`; `prepaid-subscription-fee` and `usd-api-cap` require
  `budget_usd > 0`.
- `live` and `announced` runs must not claim a finished `wall_clock_hours`.
- `not_a_grant: true` cannot coexist with a platform grant (`subscription_granted: true`,
  `subscription_grant_source: "platform"`).
- `legacy_pre_grant_rule: true` requires `subscription_granted: false` and source
  `self-paid` or `none`; a run with `legacy_pre_grant_rule: true` and source `platform`
  is rejected, and any non-platform, non-gifted run must carry the legacy flag.

## 4. Category taxonomy — dynamic creation, update & validation

`data/categories.json` (`schema: "speedrun.categories/1"`, `provider: "*"`, top-level
`qualification`) is the single source of truth; `data/manifest.json` points at it via
`taxonomy: "data/categories.json"`. Adding or updating a category/variant requires only
JSON edits — renderer/filter code reads the taxonomy at runtime and never hardcodes a
category list:

```json
{
  "schema": "speedrun.categories/1",
  "provider": "*",
  "qualification": "A run qualifies only when its subscription was granted by the platform itself — not gifted, borrowed, shared, or token-abused.",
  "categories": {
    "fleet": {
      "label": "Fleet",
      "description": "Multi-seat contact fleet working one hunt against a shared quota or budget.",
      "order": 30,
      "status": "active",
      "aliases": [],
      "variants": {
        "quota-fleet": {
          "label": "Quota fleet",
          "description": "Multi-seat fleet burning a recurring percentage quota across a shared work queue.",
          "order": 10,
          "status": "active",
          "aliases": []
        }
      }
    }
  }
}
```

Baseline taxonomy: 6 categories (`seed`, `oneshot`, `fleet`, `avalanche`, `debate`,
`company`), 8 variants (`subscription-burn`, `burst-swarm`, `goal-swarm`, `quota-fleet`,
`budget-fleet`, `staggered-waves`, `round-table`, `staffed-company`).

Lifecycle & validation rules:

- Slugs `^[a-z][a-z0-9-]*$` are immutable and globally unique across categories, variants
  and aliases; aliases resolve old deep links to the canonical slug.
- `status` is `active` | `proposed` | `deprecated`.
  - `active` variants require ≥1 run referencing them.
  - `proposed` variants may have 0 runs and must not be referenced by a run.
  - `deprecated` entries require `deprecated_at` (YYYY-MM-DD) and `deprecation_reason`;
    optional `replaced_by` must resolve to a sibling slug. Archive, never delete.
- Every run's `category` and `category_variant` resolve to an **active** category and
  **active** variant; every run belongs to exactly one variant; manifest run paths and
  ids are unique. `proposed` and `deprecated` categories/variants must have zero runs
  (migrate runs before deprecating; archive, never delete).
- Provider wildcard: `provider == "*"`, and taxonomy slugs/labels/descriptions plus new
  metric vocabulary must not contain provider brand tokens. New vocabulary stays
  provider-agnostic; existing ceiling basis naming in `manifest.limits` remains evidence.
- Manifest paths (`taxonomy`, `runs[]`) are relative to the `speedrun/` page root
  (`data/...`). Adding a run JSON also requires appending its path to
  `data/manifest.json` `runs[]`; `speedrun_dev.py check` flags orphan `data/run-*.json`
  files that are not listed in the manifest.
- Lifecycle metadata and aliases are surfaced to observers (§5/§7.5): deprecated entries
  show `retired <deprecated_at> — <deprecation_reason>` and `replaced by <label>`;
  entries with aliases show `formerly <alias...>`.

## 5. Board display contract (UI)

- Board table columns (11, in order): `#`, `Runner`, `Provider`, `Category`, `Budget`,
  `Clock`, `Mode`, `Parallel`, `Meter`, `Value`, `Status`.
  - The table carries `<caption class="visually-hidden">Token Speedrun runs with standard metrics</caption>`,
    every `<th>` has `scope="col"`, every `<td>` carries a matching `data-label` (used for
    the responsive card layout), and `.board-wrap` has
    `role="region" aria-label="Runs table" tabindex="0"`.
  - `Category` cell shows category label from taxonomy plus a variant subline
    (`<span class="board-variant">variant label</span>`).
  - `Provider` stays the run's existing provider value (evidence), never used in new
    taxonomy/vocabulary.
  - The Runner cell shows a visible qualification badge
    `<span class="board-qual" data-qualification="platform-granted|legacy-pre-grant">` and
    a JSON evidence link `<a class="run-source" href="<safeHref(run._sourcePath)>">JSON</a>`
    sourced from the manifest `runs` path.
  - Missing standard values render as `—` (em dash); real zeros render `$0` / `0%`.
  - Budget labels: free tier → `$0 · free tier`; prepaid → `$X · prepaid sub`; API cap →
    `$X · API cap` (append ` · over ceiling (legacy)` when `legacy_over_ceiling`); unknown
    paid plan → `paid plan · price n/a`.
  - Value labels: `measured-savings` → `measured`; `extrapolated-savings` → `projected`;
    `expected-claim` → `expected claim`.
- Pure helpers live in `speedrun/board.js` (ES module, no DOM/fetch) and are imported by
  `speedrun/main.js`. Required exports:
  `categoryLabel`, `variantLabel`, `formatBudgetCell`, `formatClockCell`,
  `formatParallelCell`, `formatMeterCell`, `formatValueCell`, `boardFilters`, `matchRun`,
  `parseBoardHash`, `serializeBoardHash`, `qualificationOf`, `isLegacyEvidenceRun`.
  - `boardFilters(taxonomy, runs)` returns
    `{ categories, variants, statuses, qualifications }`: active taxonomy
    categories/variants with counts, fixed statuses `closed`/`live`/`announced` (all three
    always present), and qualifications `platform-granted`/`legacy-pre-grant`.
  - `matchRun(run, filter)` filters category, variant, `filter.status` against
    `run.status`, and `filter.qualification` against `run.qualification` when provided
    else `qualificationOf(run)`; empty/missing keys are no-ops.
  - `parseBoardHash(hash, taxonomy)` returns
    `{ category, variant, status, qualification }`: active taxonomy normalization for
    category/variant (aliases resolve), status allowed `closed`/`live`/`announced`, else
    empty; qualification allowed `platform-granted`/`legacy-pre-grant`, else empty.
  - `serializeBoardHash(filter)` emits parameters in order
    `category`, `variant`, `status`, `qualification` (`category,variant,status,qualification`);
    all empty emits `#board`.
- DOM ids/classes: `#board-filters`, `#board-category-chips`, `#board-variant-chips`,
  `#board-status-chips` (`role="group" aria-label="Filter by status"`),
  `#board-qualification-chips` (`role="group" aria-label="Filter by qualification"`),
  `#board-filter-status` (`aria-live="polite"`), `#board-empty`,
  `#board-archive-notice` (hidden by default, `role="status"`),
  `#data-warning` (hidden by default, `role="alert"`), `#taxonomy`, `#taxonomy-body`.
  Rows carry `data-run-id`, `data-category`, `data-variant`, `data-status`,
  `data-qualification` (`platform-granted` or `legacy-pre-grant`); filtering toggles
  `hidden` without renumbering or dropping rows. Chips are generated dynamically from
  taxonomy/status/qualification state (`order`-sorted active entries only, including
  zero-count entries) with `aria-pressed`; an "All" chip is included per group; the four
  filter groups persist independently, category switches only clear an invalid variant,
  and chip clicks preserve keyboard focus on the matching button. Variant chips scope to
  the selected category (or all variants when no category selected).
- Deep links: `#board?category=<slug>&variant=<slug>&status=<status>&qualification=<qualification>`
  in that parameter order; aliases resolve via taxonomy for active entries; unknown
  values normalize away; other section hashes remain untouched. Update via
  `history.replaceState` (chip clicks do not scroll) and handle `hashchange`. After
  applying a board hash on load or `hashchange`, scroll the board into view;
  `scroll-padding-top` keeps sticky-header offset clear. Hardened `safeHref` rejects
  control characters and compact `//` protocol-relative paths, allowing only http(s) or
  relative paths, and closed-set enum attributes are escaped.
- `#taxonomy` panel renders all categories ordered by `order` (active, proposed and
  deprecated) with a status badge for non-active entries (`span.taxonomy-badge[data-status]`),
  label, description, `data-category` and `data-category-status`, plus all variants
  ordered by `order` with run count (`data-variant-count`), status badge when non-active,
  description and markup
  `<li data-variant="<slug>" data-variant-status="<status>" data-variant-count="<n>">`.
  Deprecated entries render `.taxonomy-meta` with `retired <deprecated_at> — <deprecation_reason>`
  and `replaced by <label or slug>` when `replaced_by` is set; entries with aliases render
  `formerly <alias1, alias2>`. When a raw board hash names a proposed/deprecated
  category/variant or its alias and active-only normalization drops it,
  `#board-archive-notice` shows the lifecycle state, label, date/reason and replacement
  link; it is cleared when not applicable. Keep active-only hash normalization contract.
  The panel also keeps the qualification rule (taxonomy/manifest), the legacy pre-rule
  note (`data-legacy-count`) stating that legacy evidence runs are shown for reference
  without claiming platform-granted qualification, and a link to `#metrics-glossary`. The
  report and rubric panels are specified in section 7.
- Loading resilience & degraded behavior: `main.js` statically imports only `board.js`;
  `report.js`/`report-ui.js` are loaded with dynamic `import()` inside try/catch after
  board/taxonomy render, writing `<p class="panel-error" role="alert">…</p>` into
  `#metrics-report-body`/`#rubric-body` on failure and continuing featured/live/cursor.
  Report render, score computation and rubric render are wrapped independently. The
  optional ledger `data/improvement-ledger.jsonl` is loaded softly (invalid/missing passes
  `null`). Manifest must be a plain object with `Array.isArray(runs)`; taxonomy is valid
  only when `categories` is a non-null non-array plain object; run entries must be plain
  objects with non-empty string `id`. Bad runs are skipped and reported; fallback taxonomy
  and skipped paths/manifest failures show visible `#data-warning` text instead of silent
  drops. Hero initial placeholders are `—`; empty/failed runs keep `—`; missing
  featured/live runs show `No featured run` / `No live strip run` (never silently fall
  back to `runs[0]`); board with zero runs shows `No runs loaded.`. A central fatal catch
  updates visible alerts and resets loading states.
- Existing hero/live/cursor/seed panels and their DOM ids keep working unchanged. Stale
  copy fixed: no "Eight runs", no "$4,519 API @ close", no "paid oauth" kicker (now
  `7 self-paid + 2 free-tier · 0 platform grants · not a grant`), `#subsidize` states
  rows are operator-paid or free-tier — never vendor grants, `#limits` reads
  `5h ≈ 25–27% of weekly` (roughly one-quarter), only the `featured_run_id` seed is
  Featured (SWE-2 is the live/Bounty strip), Cursor receipt caption reads `Aug 24 → Aug 28`.
  Title/meta/OG/Twitter metadata mention the report/rubric, `<link rel="icon" href="data:,">`
  removes the favicon 404, and a `<noscript>` summary gives 9 runs / 6 categories /
  8 variants / 90.75 rubric with a JS note. All dynamic interpolations in those panels
  are HTML-escaped, and link `href`s are restricted to http(s) or relative paths.

## 6. Validation gates

- `speedrun/scripts/validate_board.py --base speedrun/data --taxonomy speedrun/data/categories.json`
  validates taxonomy, manifest (including taxonomy pointer, canonical
  `taxonomy.qualification` / `manifest.rules.qualification` equality, top-level
  `manifest.qualification` when present, `manifest.provider == "*"` when present,
  featured/live run ids resolving, exact `api_run_ceiling_usd == 200`), runs, standard
  metrics, budget/cost-basis semantics, qualification gate (`legacy_pre_grant_rule`,
  `self-paid`/`none`, `not_a_grant` contradiction, gifted rejection), API ceiling + legacy
  flag, active-only category/variant lifecycle, and provider-agnostic vocabulary lint
  (case-folded substring for tokens ≥4 chars, word boundary for shorter tokens, catching
  concatenated/camel-case brand names). Reference Python and Rust validators enforce the
  same canonical qualification rule and provider/qualification checks.
- `speedrun/scripts/validate_ledger.py --ledger speedrun/data/improvement-ledger.jsonl --base speedrun/data --taxonomy speedrun/data/categories.json`
  validates the persisted improvement ledger against the live `report.js::scoreDataset`
  score (section 8).
- `tests/test_speedrun_board.py` (stdlib `unittest`) validates contract invariants derived
  from manifest/taxonomy (no hardcoded corpus counts or exhaustive category mappings, so
  JSON-only category/variant/run additions do not fail CI), schema/enums, null pairs,
  cross-field and budget invariants, qualification gate mutations, canonical rule
  mutations, API ceiling mutations, dynamic category lifecycle (incl. temp-copy dataset
  addition), provider vocabulary lint negatives, HTML/JS exact-signature helper tests
  with `node --check`, and a headless-Chromium DOM smoke test. Additional focused suites
  cover report panels (`tests/test_speedrun_report_panels.py`), page/board interaction
  (`tests/test_speedrun_page.py`), styles/print/responsive (`tests/test_speedrun_styles.py`),
  authoring workflow (`tests/test_speedrun_dev.py`), ledger (`tests/test_speedrun_ledger.py`)
  and CI environment guards (`tests/test_speedrun_ci_env.py`).
- `speedrun/scripts/speedrun_dev.py` provides the local authoring workflow (`check`,
  `preview`, `new-run`, `new-category`, `new-variant`; section 8.3).
- CI: Pages deploy and validate workflows both use Node 22, run an explicit
  node/Chromium preflight that fails when no browser is available (no silent skip of DOM
  smoke), and run test discovery
  `python3 -m unittest discover -s tests -p 'test_speedrun*.py' -v`. Pages runs the suite
  before `upload-pages-artifact`. Under `CI`, missing Chromium fails rather than skipping.

## 7. Standard metrics report, comparability & quality rubric (UI)

The speedrun page renders two deterministic, provider-agnostic panels computed at
runtime from the loaded manifest, taxonomy and run JSON — no hardcoded counts:

- `#metrics-report` (`<h2 id="metrics-report-title">Standard metrics report</h2>`,
  body `<div id="metrics-report-body"></div>`), with a `Report` nav link to `#metrics-report`.
- `#rubric` (`<h2 id="rubric-title">Quality rubric</h2>`,
  body `<div id="rubric-body"></div>`), with a `Rubric` nav link to `#rubric`.

### 7.1 Pure parity module — `speedrun/report.js`

`speedrun/report.js` is a pure ES module (no DOM, no fetch, no Node builtins) and a
deterministic browser port of the reference engine
(`crates/speedrun-core/src/report.rs::build_report` and
`crates/speedrun-core/src/experiment.rs::score_dataset`). Exact exports:

| Export | Shape / behavior |
|---|---|
| `STANDARD_METRIC_FIELDS` | Array of the 17 `standard_metrics` keys in contract order: `cost_basis`, `budget_usd`, `wall_clock_hours`, `clock_basis`, `mode`, `parallelization`, `parallel_units`, `parallel_unit_label`, `meter_kind`, `meter_used_percent`, `meter_window_minutes`, `tokens_total`, `value_usd`, `value_kind`, `subscription_granted`, `subscription_grant_source`, `status`. |
| `METRIC_FIELD_LABELS` | Object mapping every one of the 17 fields to a short human label (e.g. `budget_usd: "Budget (USD)"`); no provider names. |
| `DEFAULT_WEIGHTS` | `{ honesty: 20, completeness: 15, consistency: 15, compatibility: 15, ux: 15, tests: 12, docs: 8 }` (sums to 100). |
| `AXIS_LABELS` | `{ honesty: "Honesty", completeness: "Completeness", consistency: "Consistency", compatibility: "Compatibility", ux: "UX", tests: "Tests", docs: "Docs" }`. |
| `AXIS_DESCRIPTIONS` | One concise description per axis (see section 7.4). |
| `buildReport(runs, taxonomy, manifest)` | Deterministic `build_report` port; raw JSON inputs, missing arrays treated as `[]`; output keys below. |
| `scoreDataset(runs, taxonomy, manifest, weights)` | Deterministic `score_dataset` port; returns `{ axes: { honesty, completeness, consistency, compatibility, ux, tests, docs }, total }` only. |
| `gateCandidate(before, after)` | Recursive-improvement gate: `true` iff `before.total` and `after.total` are finite numbers, `after.total > before.total` strictly, `after.errors` is not blocking, and (when both axes are plain objects) no finite axis in `before.axes` is missing or regressed below `before` (1e-9 epsilon). |

`buildReport` output shapes (deterministic ordering; JSON equality ignores key order):

- `dataset`: `{ runs, categories, variants, variants_covered, coverage: { variants_covered, variants_total, categories_covered, categories_total, runs_with_standard_metrics } }`.
- `status_counts`: `{ closed, live, announced }` (plus `missing` only if > 0), counted from
  `standard_metrics.status` else top-level `status`.
- `category_counts`: `{ <slug>: { label, count, variants: { <variant-slug>: count } } }`
  including every taxonomy category/variant (zero where no runs) plus any run-referenced
  unknown slug.
- `budget_classes`: `{ null, zero, positive, cost_basis: { prepaid-subscription-fee, usd-api-cap, paid-plan-price-unknown, free-tier } }`
  (include `negative` only if > 0); uses `standard_metrics.budget_usd` when the
  `standard_metrics` block exists, else top-level `budget_usd`.
- `qualification`: `{ platform_granted, legacy_pre_grant, self_paid, none, gifted, invalid }`.
  Valid platform grant = `subscription_granted === true` and
  `subscription_grant_source === "platform"` and `legacy_pre_grant_rule !== true` and
  `not_a_grant !== true`. Valid legacy pre-grant = `legacy_pre_grant_rule === true` and
  `subscription_granted === false` and source `self-paid` or `none`. Tier partition:
  platform (valid) else legacy (valid) else invalid; `self_paid` / `none` / `gifted`
  tallies count raw `subscription_grant_source` values; missing `standard_metrics`
  increments `invalid`.
- `api_ceiling`: `{ ceiling_usd, within, legacy_over, over_unflagged }` where
  `ceiling_usd = manifest.limits?.api_run_ceiling_usd ?? null`. Only
  `cost_basis === "usd-api-cap"` runs count: flagged `legacy_over_ceiling === true` and
  over ceiling (or ceiling absent) → `legacy_over`; over ceiling without flag →
  `over_unflagged`; otherwise with both budget and ceiling present → `within`.
- `standard_metrics_null_coverage`: object with all 17 `STANDARD_METRIC_FIELDS` in contract
  order mapped to the count of runs where the field is non-null (non-nullable fields count
  whenever the `standard_metrics` block exists).
- `value_kinds`: `{ measured-savings, extrapolated-savings, expected-claim, null }`
  (`null` includes missing `standard_metrics` or `value_kind`).
- `comparability`: `{ flat_cross_category_ranking: false, note: "Comparisons are only valid within a category (and preferably the same variant); no flat cross-category ranking is emitted.", categories: { <slug>: { label, description, count, variants: { <variant-slug>: count }, variants_with_runs, note } } }`.
  Per-category `note`: 0 runs → `No runs yet in {label}; nothing to compare.`;
  `variants_with_runs <= 1` → `Compare runs only within {label} ({count} run(s), {variants_with_runs} variant(s) with runs); do not rank against other categories.`;
  else → `Compare runs only within {label} ({count} run(s) across {variants_with_runs} variants with runs); variants are not interchangeable, and no cross-category ranking is valid.`
  No provider names appear in report notes or labels.

`scoreDataset` port rules: every axis score is clamped to 0..=100 and rounded to 2
decimals; `total` is the weighted average of the seven axis scores clamped 0..=100 and
rounded to 2 decimals; weights default to `DEFAULT_WEIGHTS` when omitted or null; custom
weights are normalized over positive finite weights (missing axes get weight 0; a
non-positive sum yields total 0). Every axis formula and raw optional-field check from
`experiment.rs` (manifest schema/provider/qualification/rules/limits; taxonomy
provider/schema/qualification; raw `run.provider`; docs/tests/honesty/completeness/
consistency/compatibility/ux formulas) is ported exactly, with no time, randomness or
external state.

Contract-hardened rules (C1): normalized-whitespace equality to the canonical
qualification rule (`A run qualifies only when its subscription was granted by the
platform itself — not gifted, borrowed, shared, or token-abused.`) is required for
`taxonomy.qualification` and `manifest.rules.qualification`; top-level
`manifest.qualification`, when present, must normalize-equal it, and top-level
`manifest.provider`, when present, must be `"*"`. `qualificationMentionsRule(text)`
accepts only text that normalizes to the canonical rule (reversed/weak phrasings are
rejected). Completeness requires `manifest.qualification` present AND normalized-equal to
taxonomy qualification (present-but-wrong earns no point; absent still earns 0). On the
ds4cc dataset the total remains **90.75** with the exact same 7 axes (honesty 100,
completeness 75.58, consistency 100, compatibility 85, ux 100, tests 88.89, docs 75), and
`scoreDataset` keeps the exact return shape `{ axes, total }`.

`gateCandidate(before, after)`: blocking `after.errors` means a number `> 0`, a non-empty
array, or boolean `true`; absent, `null`, `0`, `[]` and `false` do not block. Promotion
requires strict total improvement (`after.total > before.total`) and, when both
`before.axes` and `after.axes` are plain objects, axis non-regression: every key in
`before.axes` with a finite numeric value must have a finite numeric value in
`after.axes` that is `>= before[axis] - 1e-9`; a missing or non-numeric key blocks
promotion. Empty or absent `before.axes` keeps the old total/errors behavior. Equal or
lower totals, a blocking error, or any axis regression are rejected.

Parity target: on the ds4cc dataset (`speedrun/data/manifest.json`,
`data/categories.json`, 9 runs) `buildReport` equals the `speedrun-reference report` JSON
and `scoreDataset` equals `speedrun-reference experiment score`.

### 7.2 Glossary module — `speedrun/metrics-glossary.js`

New pure ES module `speedrun/metrics-glossary.js` exports:

- `METRIC_FIELD_DESCRIPTIONS`: one provider-agnostic sentence for every one of the 17
  `STANDARD_METRIC_FIELDS` (no provider, product or plan names).
- `GLOSSARY_POLICY`: object/strings covering the null/zero policy, paired-null rules,
  budget cost-basis rules, value-kind semantics, meter semantics, the qualification tier
  partition versus raw grant-source tallies, API ceiling scope (`$200`, only
  `cost_basis: usd-api-cap`, `legacy_over_ceiling` exception, anchored to the highest
  frontier monthly OAuth tier as of 2026-12-16 without brand names), and a link to
  `docs/METRICS.md`.

### 7.3 Report & rubric panel rendering — `speedrun/report-ui.js`

`main.js` dynamically imports `buildReport`, `scoreDataset`, `DEFAULT_WEIGHTS` from
`./report.js` and `renderReportPanel`, `renderRubricPanel` from `./report-ui.js` inside
try/catch after board/taxonomy render (a load failure writes
`<p class="panel-error" role="alert">…</p>` into `#metrics-report-body` and
`#rubric-body` and continues to featured/live/cursor). It also loads the optional ledger
`data/improvement-ledger.jsonl` softly (missing/invalid JSONL lines are ignored and
`ledger` is `null`), and after `renderTaxonomy(...)` computes
`const report = buildReport(runs, taxonomy, manifest)` and
`const rubric = scoreDataset(runs, taxonomy, manifest, DEFAULT_WEIGHTS)` and renders both
panels, passing parsed ledger entries to `renderRubricPanel`. `speedrun/report-ui.js`
exports:

- `renderReportPanel({ host, report, taxonomy, runs, manifest })` populates
  `#metrics-report-body`; every string is escaped via `escapeHtml()`:
  - dataset cards with `data-report-runs`, `data-report-categories`,
    `data-report-variants`, `data-report-sm`; labels "runs on the board", "categories
    covered", "variants covered", "with standard metrics";
  - qualification block `data-qualification-tiers` listing platform-granted, legacy
    pre-grant, self-paid, none, gifted and invalid counts with
    `data-report-qualification="<key>"`, plus the qualification rule from
    `taxonomy.qualification || manifest.rules?.qualification || ""`; an added
    explanation distinguishes the mutually exclusive tiers (platform-granted / legacy
    pre-grant / invalid) from the overlapping raw grant-source tallies (self-paid / none
    / gifted): legacy tier = self-paid + none, gifted is always rejected, invalid =
    missing or contradictory metrics;
  - API ceiling block `data-api-ceiling` showing `$<ceiling>` (or `—`) and within /
    legacy_over / over_unflagged counts with the legacy-over-ceiling note, clarifying it
    applies to `cost_basis: usd-api-cap` runs only, is anchored to the 2026-12-16 highest
    frontier monthly OAuth tier, and that flagged over-ceiling runs are the
    `legacy_over_ceiling: true` pre-ceiling exception;
  - status, budget classes (`cost_basis` + null/zero/positive) and value kinds as concise
    labeled count lists with `data-status-counts`, `data-budget-classes`,
    `data-value-kinds`; unknown keys in `report.value_kinds` are appended dynamically like
    status and cost-basis keys;
  - coverage table/list: exactly 17 `.coverage-row` elements in `STANDARD_METRIC_FIELDS`
    order, each `data-field="<field>" data-count="<count>"` with `<code>field</code>`,
    human label from `METRIC_FIELD_LABELS`, `<span class="coverage-count">count/total</span>`,
    and bar `.coverage-bar > .coverage-fill` with width `Math.round(count/total*100)%`
    (`0` when total is 0); each `.coverage-bar` has `role="progressbar"`, `aria-label`,
    `aria-valuemin="0"`, `aria-valuemax="<totalRuns>"`, `aria-valuenow="<count>"`,
    `aria-valuetext="<count> of <totalRuns> (<pct>%)"`, and no `aria-hidden` on the bar
    element (the inner fill may be `aria-hidden`);
  - comparability block `data-flat-ranking="false"` with the explicit note and one item
    per `report.comparability.categories` entry (sorted by taxonomy order when taxonomy is
    present, else key order) showing label, `N run(s) · M variant(s) with runs`, and the
    per-category note; additionally a per-variant breakdown from `item.variants` using
    taxonomy variant labels and counts (`data-comparability-variant="<slug>"
    data-count="<n>"`), per-category status composition derived from `runs` (e.g.
    `1 run · 1 live · 0 closed`) with `no closed runs to compare yet` when the closed
    count is 0, and an explicit rule line containing `same category and variant` and
    `no flat cross-category ranking`;
  - a `<details id="metrics-glossary" class="report-glossary">` appended inside the host
    with `<summary>Metric definitions &amp; reading guide</summary>`, policy bullets, 17
    `.glossary-row[data-field]` rows (`<code>field</code>`, human label, description from
    `METRIC_FIELD_DESCRIPTIONS`), budget/value/meter key explanations, the qualification
    tier partition explanation, ceiling scope note and a link to `docs/METRICS.md`; all
    strings escaped.
- `renderRubricPanel({ host, rubric, weights, ledger })` populates `#rubric-body`:
  - `.rubric-total` with `data-rubric-total="<total>"` showing the total and `/ 100`
    (visible `/ 100` or `aria-valuetext` for total and axis scores);
  - exactly 7 `.rubric-axis` rows in order `honesty`, `completeness`, `consistency`,
    `compatibility`, `ux`, `tests`, `docs`, each with `data-axis="<axis>"
    data-score="<score>"`, label from `AXIS_LABELS`, weight from `DEFAULT_WEIGHTS`/`weights`,
    score, `.rubric-bar > .rubric-fill` with width `score%`, and description from
    `AXIS_DESCRIPTIONS`; each `.rubric-bar` has `role="progressbar"`, `aria-label`,
    `aria-valuemin="0"`, `aria-valuemax="100"`, `aria-valuenow`, `aria-valuetext`, and no
    `aria-hidden` on the bar element;
  - optional `ledger`: when a non-empty array of parsed JSONL objects is passed, baseline
    is the first entry total (formatted without a trailing `.0`, e.g. `39.2`),
    `data-baseline="<baseline>"`, and `<ol class="rubric-trail" data-ledger-entries="<n>">`
    renders `<li class="rubric-trail-entry" data-seq data-candidate data-decision
    data-date data-total data-delta>` showing seq, candidate, decision, date, total and
    delta vs the previous entry (baseline has no delta); the latest entry is highlighted
    and `.rubric-trail-warning` shows
    `ledger last entry is stale (<last>) vs live score (<current>)` on mismatch. If the
    ledger is absent/empty, keep the old gate paragraph with baseline `39.2` fallback;
  - null/invalid rubric renders `—` and `rubric unavailable` (never `0`/`100`).

### 7.4 Rubric axes, weights & recursive-improvement gate

| Axis | Weight | Description |
|---|---:|---|
| Honesty | 20 | grant and qualification truth, API ceiling, null pairs and bounds |
| Completeness | 15 | `standard_metrics` presence and documented evidence fill |
| Consistency | 15 | unique run ids, category/variant resolution and manifest linkage |
| Compatibility | 15 | active variant coverage, provider wildcard and taxonomy lifecycle |
| UX | 15 | taxonomy metadata coverage and per-run display readiness |
| Tests | 12 | verification-readiness signals (ceiling anchor, rule parity, linkage) |
| Docs | 8 | metadata and qualification documentation coverage |

Weights sum to 100. Recursive-improvement gate rule: promote a candidate only when its
`total` strictly improves on `before.total`, its `errors` are not blocking, and no axis
regresses (`gateCandidate(before, after)`; axis non-regression applies when both axes
objects are present, with 1e-9 epsilon and missing keys blocking). The recorded baseline
is **39.2** (first ledger entry, `axes: null` — its historical axis breakdown was not
recorded and is never fabricated); the current measured total on the 9-run dataset is
**90.75** (2026-12-16 — honesty 100, completeness 75.58, consistency 100, compatibility
85, ux 100, tests 88.89, docs 75), stored in `speedrun/data/improvement-ledger.jsonl` and
rendered in the rubric trail when available. No flat cross-category ranking is emitted
anywhere: comparisons stay within the same category and variant.

### 7.5 Taxonomy panel — variant run counts, lifecycle metadata & archive notice

`main.js` extends `renderTaxonomy(taxonomy, manifest, runs)` to render all categories
ordered by `order` (active, proposed and deprecated) with a status badge for non-active
entries (`span.taxonomy-badge[data-status]`), label, description,
`data-category`/`data-category-status`, variants ordered by `order` with run count
(`data-variant-count`), status badge when non-active, description, and markup
`<li data-variant="<slug>" data-variant-status="<status>" data-variant-count="<n>">`.
Deprecated entries add `.taxonomy-meta` with
`retired <deprecated_at> — <deprecation_reason>` and `replaced by <label or slug>` when
`replaced_by` is set; aliases render `formerly <alias1, alias2>`. Active-only hash
normalization is preserved, but when a raw hash names a proposed/deprecated entry or its
alias, `#board-archive-notice` becomes visible with the lifecycle state, label,
date/reason and replacement link, and clears when not applicable. The qualification
block, legacy pre-rule evidence note with `data-legacy-count` (linking to
`#metrics-glossary`), `.taxonomy-grid` and `.taxonomy-category[data-category]` remain.
Proposed and deprecated entries show zero runs by lifecycle invariant.

### 7.6 Styling, print, responsive, browser baseline & tests

`style.css` adds report grid/cards, columns/lists, coverage rows/bars, rubric total/axes/
bars, taxonomy badge/variant-meta styles, plus new panel classes `.report-glossary`,
`.glossary-row`, `.comparability-rule`, `.comparability-variants`, `.board-qual`,
`.run-source`, `.board-archive-notice`, `.data-warning`, `.panel-error`, `.rubric-trail`,
`.rubric-trail-entry`, `.rubric-trail-warning`, `.rubric-score-out-of` and
`.visually-hidden`, using existing CSS variables with plain fallbacks.

- **Contrast & fallbacks:** `--faint` is brightened to pass AA on the panel background
  (e.g. `#738c94`), `--line` has an `rgba()` fallback guarded by
  `@supports (color: color-mix(in oklab, #e8f0f2 12%, transparent))`, `.taxonomy-badge`
  borders use ≥60% mix and ≥0.75rem text, `.coverage-fill` starts at `var(--teal)`, and
  direct `color-mix` uses (`.top`, `.panel.live`, `.curve-fill`, `.last-msg`) carry
  fallbacks.
- **Anchors & responsive:** `html { scroll-padding-top: 10.5rem; }` and
  `section[id], #main { scroll-margin-top: 10.5rem; }` clear the sticky header; at
  `max-width: 720px .top` becomes static, margins drop to `1rem`, `.board` becomes stacked
  cards via `td[data-label]::before`, and the page has no horizontal overflow at 360/390px.
  Desktop `.board` fits without horizontal scroll; `main` is centered at 1280px; receipt
  image reserves `aspect-ratio: 1076 / 589`; filter chips keep ≥36px touch height.
- **Print (`@media print`):** light theme token overrides (`--bg`/`--panel` `#fff`,
  `--text` `#111`, `--muted` `#333`, `--faint` `#555`, `--line` `#bbb`, accented colors
  darkened for contrast), `.top` static, nav/filter chrome hidden, `.board-wrap`
  `overflow: visible`, `.board` full width at 8pt, `thead { display: table-header-group; }`,
  `break-inside: avoid` on cards/rows/blocks/axes/taxonomy items/comparability items/
  coverage rows/ledger entries/glossary rows, `h2, h3 { break-after: avoid; }`, bars
  `print-color-adjust: exact`, and links inherit text color.
- **Browser baseline & zero external deps:** modern evergreen baseline **ES2021**
  (optional chaining/nullish coalescing/`replaceAll`; no ES2022 `.at(-1)` — use explicit
  indexing), with CSS `color-mix` behind progressive fallbacks as above. All modules use
  relative imports only, zero external requests/assets, and
  `<link rel="icon" href="data:,">` avoids the favicon 404.
- **Tests:** `tests/test_speedrun_board.py` syntax-checks `speedrun/report.js`,
  `speedrun/report-ui.js`, `speedrun/metrics-glossary.js`, `speedrun/main.js` and
  `speedrun/board.js` with `node --check`, runs Node harnesses over exports, synthetic
  fixtures, scoring properties, `gateCandidate` (including axis non-regression), canonical
  rule checks and actual-dataset invariants/parity, checks the rendered DOM
  (`#metrics-report-body`: 17 coverage rows, glossary, `$200` ceiling, no flat
  cross-category ranking; `#rubric-body`: 7 axis rows, total, baseline/ledger trail;
  board status/qualification chips and deep links), and asserts these docs mention the
  report/rubric panels, weights and gate. Additional suites are listed in section 6; CI
  runs `python3 -m unittest discover -s tests -p 'test_speedrun*.py' -v`.

## 8. Improvement ledger, authoring workflow, browser baseline & CI

### 8.1 Persisted improvement ledger — `speedrun/data/improvement-ledger.jsonl`

Append-only JSONL (one compact JSON object per line, trailing newline) recording accepted
rubric states — the baseline and each promoted candidate. Rejected candidates are not
written. Seed (2026-12-16):

| seq | candidate | decision | total | axes | provenance |
|---:|---|---|---:|---|---|
| 1 | `baseline-a14` | `baseline` | `39.2` | `null` | `source: docs/AXES.md#A14` (recorded baseline; axis breakdown not preserved, never fabricated) |
| 2 | `round2-report-rubric` | `promote` | `90.75` | honesty 100, completeness 75.58, consistency 100, compatibility 85, ux 100, tests 88.89, docs 75 | `commit: 5fa1da6`, `errors: []`, `evidence: speedrun-reference experiment score + speedrun/report.js::scoreDataset` |

Entry schema & invariants: each line is a JSON object with contiguous `seq` starting at
1; `candidate` non-empty and globally unique; `decision` is `baseline` only on the first
entry and `promote` thereafter; `date` is a valid `YYYY-MM-DD`; `total` is a finite number
in `0..100` rounded to at most 2 decimals; `weights` has the exact 7 axes and sums to 100;
`axes` is `null` only on the baseline and otherwise has the exact 7 axes (finite `0..100`)
whose weights-normalized average rounds to `total`; optional `errors` must not be
blocking (`number > 0`, non-empty array, or `true` blocks); optional `commit` is 7–40
lowercase hex; totals strictly increase between entries; axes must not regress between
entries; and the latest entry total and axes exactly match the live dataset score from
Node `speedrun/report.js::scoreDataset` (90.75 on the current 9-run dataset). Empty lines,
a UTF-8 BOM, malformed JSON and non-object lines are rejected.

### 8.2 Ledger validator — `speedrun/scripts/validate_ledger.py`

Stdlib-only Python 3 CLI:

```bash
python3 speedrun/scripts/validate_ledger.py \
  --ledger speedrun/data/improvement-ledger.jsonl \
  --base speedrun/data --taxonomy speedrun/data/categories.json
```

It parses and validates the JSONL schema, contiguous `seq`, unique `candidate`,
baseline/promote decisions, dates, finite totals, exact 7-axis weights summing to 100,
axes/weighted-total agreement, non-blocking errors, strictly increasing totals, gate
axis non-regression and latest-entry parity with the live Node score computed from
`speedrun/report.js::scoreDataset` (Node resolved from `PATH` or
`~/.local/share/fnm/aliases/default/bin/node`). It prints a JSON summary with `ok`,
`entries`, `baseline`, `latest`, `live` and `errors`, and exits 0 when valid, 1 otherwise.
`tests/test_speedrun_ledger.py` validates the real ledger and rejects mutations: wrong
`seq`, duplicate candidate, non-null baseline axes, regressing total, blocking errors,
weights/axes mismatches, axis regression and a stale last score.

### 8.3 Authoring workflow — `speedrun/scripts/speedrun_dev.py`

Stdlib-only Python 3 script (no root `package.json` dependency):

```bash
python3 speedrun/scripts/speedrun_dev.py check [--no-tests]
python3 speedrun/scripts/speedrun_dev.py preview [--port 0|N]
python3 speedrun/scripts/speedrun_dev.py new-run --id <id> --category <cat> --variant <var> [--file <path>] [--title <t>]
python3 speedrun/scripts/speedrun_dev.py new-category --slug --label --description [--status proposed]
python3 speedrun/scripts/speedrun_dev.py new-variant --category --slug --label --description [--status proposed]
```

- `check` runs `validate_board.py`, scans `speedrun/data/run-*.json` for orphan files not
  listed in manifest, runs Node `report.js` to print the report/rubric summary, and runs
  the speedrun tests unless `--no-tests`; exits nonzero on any failure.
- `preview` serves `speedrun/` over stdlib HTTP (`ThreadingHTTPServer`), prints
  `http://127.0.0.1:<port>/index.html` and handles Ctrl-C cleanly; pages must be served
  over HTTP (`file://` blocks ES modules/fetch).
- `new-run` writes a JSON skeleton with `provider: "*"`, category/variant and all 17
  `standard_metrics` keys set to `null` (no fabricated values), appends
  `data/run-<safe-id>.json` to `manifest.json` `runs[]`, rejects duplicate ids/paths and
  never overwrites an existing file.
- `new-category`/`new-variant` insert entries with `order = max + 10`, `aliases: []`,
  default `status: "proposed"`, reject duplicate/invalid slugs and validate via
  `validate_board.py::validate_taxonomy` before writing (refusing to mutate on failure).

### 8.4 Browser baseline, print & responsive summary

- **JS baseline:** ES2021 evergreen syntax (`?.`, `??`, `replaceAll`, `Object.fromEntries`);
  avoid ES2022-only methods such as `Array.prototype.at(-1)`. Zero external dependencies
  and no CDN/remote assets; all imports are relative static/dynamic module imports.
- **CSS baseline:** `color-mix(in oklab, ...)` is progressive enhancement only, guarded by
  `@supports` with plain `rgba()` fallbacks for `--line` and direct uses; no CSS nesting,
  `:has()`, container queries or other newer-only features. `--faint` meets AA (≥4.5:1)
  on panel backgrounds.
- **Responsive:** no page-level horizontal overflow at 320–1280px; the 11-column board
  fits on desktop and becomes stacked cards with `td[data-label]::before` at ≤720px;
  sticky header becomes static on mobile; chips compact with adequate touch targets.
- **Print:** `@media print` uses light tokens, static header, no nav/filter chrome,
  full-width 8pt table with repeating `thead`, unbroken cards/rows/blocks, exact bar
  colors, and readable contrast in background-off PDF output.
- **CI wiring:** both `.github/workflows/pages.yml` and `.github/workflows/validate.yml`
  use Node 22, run a preflight that fails if `node` or Chromium/Chrome is missing, and run
  `python3 -m unittest discover -s tests -p 'test_speedrun*.py' -v`; Pages runs the suite
  before `upload-pages-artifact`. `tests/test_speedrun_ci_env.py` asserts the workflow
  guards/command and, under `CI`, that a browser binary and Node are present so DOM smoke
  cannot silently skip. `validate_board.py` and `validate_ledger.py` remain standalone
  gates.
