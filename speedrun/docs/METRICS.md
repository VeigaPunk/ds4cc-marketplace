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
- `#taxonomy` panel renders each active category and its variants (labels/descriptions)
  plus the qualification rule (taxonomy/manifest) and a note that legacy pre-rule
  evidence runs are shown for reference without claiming platform-granted qualification.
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
