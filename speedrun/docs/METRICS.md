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
  metric vocabulary must not contain provider brand tokens.

## 5. Board display contract (UI)

- Board table columns (11, in order): `#`, `Runner`, `Provider`, `Category`, `Budget`,
  `Clock`, `Mode`, `Parallel`, `Meter`, `Value`, `Status`.
  - `Category` cell shows category label from taxonomy plus a variant subline
    (`<span class="board-variant">variant label</span>`).
  - `Provider` stays the run's existing provider value (evidence), never used in new
    taxonomy/vocabulary.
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
  `parseBoardHash`, `serializeBoardHash`.
- DOM ids/classes: `#board-filters`, `#board-category-chips`, `#board-variant-chips`
  (`role="group"`), `#board-filter-status` (`aria-live="polite"`), `#board-empty`,
  `#taxonomy`, `#taxonomy-body`. Rows carry `data-run-id`, `data-category`,
  `data-variant`, `data-status`, `data-qualification` (`platform-granted` or
  `legacy-pre-grant`); filtering toggles `hidden` without renumbering or dropping rows.
  Chips are generated dynamically from taxonomy (`order`-sorted active entries only,
  including active entries with count 0) with `aria-pressed`; an "All" chip is included.
  Variant chips scope to the selected category (or all variants when no category
  selected). `parseBoardHash` resolves only active categories/variants (and their
  aliases).
- Deep links: `#board?category=<slug>&variant=<slug>`; aliases resolve via taxonomy;
  unknown values normalize away; other section hashes remain untouched. Update via
  `history.replaceState` and handle `hashchange`.
- `#taxonomy` panel renders all categories ordered by `order` (active, proposed and
  deprecated) with a status badge for non-active entries (`span.taxonomy-badge[data-status]`),
  label and description, plus all variants ordered by `order` with run count
  (`data-variant-count`), status badge when non-active, description and markup
  `<li data-variant="<slug>" data-variant-status="<status>" data-variant-count="<n>">`.
  It also keeps the qualification rule (taxonomy/manifest) and the legacy pre-rule note
  (`data-legacy-count`) stating that legacy evidence runs are shown for reference
  without claiming platform-granted qualification. The report and rubric panels are
  specified in section 7.
- Existing hero/live/cursor/seed panels and their DOM ids keep working unchanged. Stale
  copy fixed: no "Eight runs", no "$4,519 API @ close". All dynamic interpolations in
  those panels are HTML-escaped, and link `href`s are restricted to http(s) or relative
  paths.

## 6. Validation gates

- `speedrun/scripts/validate_board.py --base speedrun/data --taxonomy speedrun/data/categories.json`
  validates taxonomy, manifest (including taxonomy pointer, rules.qualification
  consistency, featured/live run ids resolving, exact `api_run_ceiling_usd == 200`),
  runs, standard metrics, budget/cost-basis semantics, qualification gate
  (`legacy_pre_grant_rule`, `self-paid`/`none`, `not_a_grant` contradiction, gifted
  rejection), API ceiling + legacy flag, active-only category/variant lifecycle, and
  provider-agnostic vocabulary lint (case-folded substring for tokens ≥4 chars, word
  boundary for shorter tokens, catching concatenated/camel-case brand names).
- `tests/test_speedrun_board.py` (stdlib `unittest`) validates contract invariants derived
  from manifest/taxonomy (no hardcoded corpus counts or exhaustive category mappings, so
  JSON-only category/variant/run additions do not fail CI), schema/enums, null pairs,
  cross-field and budget invariants, qualification gate mutations, API ceiling
  mutations, dynamic category lifecycle (incl. temp-copy dataset addition), provider
  vocabulary lint negatives, HTML/JS exact-signature helper tests with `node --check`,
  and a headless-Chromium DOM smoke test when a browser is available.
- CI: Pages deploy workflow runs `python3 -m unittest -v tests.test_speedrun_board`
  before upload; validate workflow runs it on PRs/pushes.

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
| `AXIS_DESCRIPTIONS` | One concise description per axis (see section 7.3). |
| `buildReport(runs, taxonomy, manifest)` | Deterministic `build_report` port; raw JSON inputs, missing arrays treated as `[]`; output keys below. |
| `scoreDataset(runs, taxonomy, manifest, weights)` | Deterministic `score_dataset` port; returns `{ axes: { honesty, completeness, consistency, compatibility, ux, tests, docs }, total }` only. |
| `gateCandidate(before, after)` | Recursive-improvement gate: `true` iff `before.total` and `after.total` are finite numbers, `after.total > before.total` strictly, and `after.errors` is not blocking. |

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

`gateCandidate(before, after)`: blocking `after.errors` means a number `> 0`, a non-empty
array, or boolean `true`; absent, `null`, `0`, `[]` and `false` do not block. Promotion
requires strict improvement, so equal or lower totals are rejected.

Parity target: on the ds4cc dataset (`speedrun/data/manifest.json`,
`data/categories.json`, 9 runs) `buildReport` equals the `speedrun-reference report` JSON
and `scoreDataset` equals `speedrun-reference experiment score`.

### 7.2 Report & rubric panel rendering — `speedrun/report-ui.js`

`main.js` imports `buildReport`, `scoreDataset`, `DEFAULT_WEIGHTS` from `./report.js`
and `renderReportPanel`, `renderRubricPanel` from `./report-ui.js`. After
`renderTaxonomy(...)` it computes
`const report = buildReport(runs, taxonomy, manifest)` and
`const rubric = scoreDataset(runs, taxonomy, manifest, DEFAULT_WEIGHTS)` and renders both
panels. `speedrun/report-ui.js` exports:

- `renderReportPanel({ host, report, taxonomy, runs, manifest })` populates
  `#metrics-report-body`; every string is escaped via `escapeHtml()`:
  - dataset cards with `data-report-runs`, `data-report-categories`,
    `data-report-variants`, `data-report-sm`; labels "runs on the board", "categories
    covered", "variants covered", "with standard metrics";
  - qualification block `data-qualification-tiers` listing platform-granted, legacy
    pre-grant, self-paid, none, gifted and invalid counts with
    `data-report-qualification="<key>"`, plus the qualification rule from
    `taxonomy.qualification || manifest.rules?.qualification || ""`;
  - API ceiling block `data-api-ceiling` showing `$<ceiling>` (or `—`) and within /
    legacy_over / over_unflagged counts with the legacy-over-ceiling note;
  - status, budget classes (`cost_basis` + null/zero/positive) and value kinds as concise
    labeled count lists with `data-status-counts`, `data-budget-classes`,
    `data-value-kinds`;
  - coverage table/list: exactly 17 `.coverage-row` elements in `STANDARD_METRIC_FIELDS`
    order, each `data-field="<field>" data-count="<count>"` with `<code>field</code>`,
    human label from `METRIC_FIELD_LABELS`, `<span class="coverage-count">count/total</span>`,
    and bar `.coverage-bar > .coverage-fill` with width `Math.round(count/total*100)%`
    (`0` when total is 0);
  - comparability block `data-flat-ranking="false"` with the explicit note and one item
    per `report.comparability.categories` entry (sorted by taxonomy order when taxonomy is
    present, else key order) showing label, `N run(s) · M variant(s) with runs`, and the
    per-category note.
- `renderRubricPanel({ host, rubric, weights })` populates `#rubric-body`:
  - `.rubric-total` with `data-rubric-total="<total>"` showing the total and `/ 100`;
  - exactly 7 `.rubric-axis` rows in order `honesty`, `completeness`, `consistency`,
    `compatibility`, `ux`, `tests`, `docs`, each with `data-axis="<axis>"
    data-score="<score>"`, label from `AXIS_LABELS`, weight from `DEFAULT_WEIGHTS`/`weights`,
    score, `.rubric-bar > .rubric-fill` with width `score%`, and description from
    `AXIS_DESCRIPTIONS`;
  - gate note `data-baseline="39.2"` explaining strict-improvement + no-blocking-errors
    promotion and the recorded baseline `39.2 → current total`.

### 7.3 Rubric axes, weights & recursive-improvement gate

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
`total` strictly improves on `before.total` with no blocking `errors`
(`gateCandidate(before, after)`). The recorded baseline is **39.2**; the current measured
total on the 9-run dataset is **90.75** (2026-12-16 — honesty 100, completeness 75.58,
consistency 100, compatibility 85, ux 100, tests 88.89, docs 75). No flat cross-category
ranking is emitted anywhere: comparisons stay within a category (and preferably the same
variant).

### 7.4 Taxonomy panel — variant run counts & lifecycle statuses

`main.js` extends `renderTaxonomy(taxonomy, manifest, runs)` to render all categories
ordered by `order` (active, proposed and deprecated) with a status badge for non-active
entries (`span.taxonomy-badge[data-status]`), label and description; variants are ordered
by `order` and every variant shows its run count (`data-variant-count`), a status badge
when non-active, a description, and markup
`<li data-variant="<slug>" data-variant-status="<status>" data-variant-count="<n>">`.
The qualification block, legacy pre-rule evidence note with `data-legacy-count`,
`.taxonomy-grid` and `.taxonomy-category[data-category]` remain. Proposed and deprecated
entries show zero runs by lifecycle invariant.

### 7.5 Styling & tests

`style.css` adds report grid/cards, columns/lists, coverage rows/bars, rubric total/axes/
bars and taxonomy badge/variant-meta styles using existing CSS variables, responsive at
`<=720px` with no horizontal overflow. `tests/test_speedrun_board.py` syntax-checks
`speedrun/report.js` and `speedrun/report-ui.js` with `node --check`, runs a Node harness
over exports, synthetic fixtures, scoring properties, `gateCandidate` and actual-dataset
invariants/parity, checks the rendered DOM (`#metrics-report-body`: 17 coverage rows,
`$200` ceiling, no flat cross-category ranking; `#rubric-body`: 7 axis rows, total, 39.2
baseline), and asserts these docs mention the report/rubric panels, weights and gate.
