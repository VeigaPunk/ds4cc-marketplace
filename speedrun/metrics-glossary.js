// Provider-agnostic metric definitions and reading policy for the report panel.
// Pure data module: no DOM, no fetch, no Node builtins.

export const METRIC_FIELD_DESCRIPTIONS = {
  cost_basis:
    "How the run's budget is accounted: a prepaid subscription fee, a capped API budget, an unknown paid-plan price, or a free tier.",
  budget_usd:
    "Declared USD budget or paid price; null when a paid plan's price is unknown, and 0 only for a free tier.",
  wall_clock_hours:
    "Normalized operational wall-clock duration in hours; null when no duration is known.",
  clock_basis:
    "How wall-clock hours were measured (declared window, goal clock, session elapsed, measured at close, or self-reported estimate); null iff wall_clock_hours is null.",
  mode: "Execution mode class (agent, debate, or company), independent of category.",
  parallelization: "Short provider-agnostic description of the run's parallel shape.",
  parallel_units:
    "Countable parallel units when defensible; null when the parallel shape is not countable.",
  parallel_unit_label:
    "Unit label for parallel_units (concurrent agents, peers, L1 seats, or satellites); null iff parallel_units is null.",
  meter_kind:
    "Which kind of quota or budget meter the run reports: subscription burn, weekly quota, monthly included, weekly credits, API budget, or free quota.",
  meter_used_percent:
    "Share of the metered quota consumed, on a 0–100 scale; non-null implies meter_kind is non-null.",
  meter_window_minutes:
    "Length of the meter window in minutes only when explicitly stated; otherwise null.",
  tokens_total:
    "Tokens counted or consumed when reported; null when no token count is available.",
  value_usd:
    "Headline value in USD; null together with value_kind when no value is claimed, and measured savings are preferred for the headline.",
  value_kind:
    "Kind of value behind value_usd: measured savings, extrapolated savings, or an expected claim.",
  subscription_granted:
    "Whether the subscription was granted by the platform itself; true only for a platform grant and false for legacy pre-rule evidence.",
  subscription_grant_source:
    "Raw source of the subscription: platform, self-paid, gifted, or none; only platform qualifies and gifted is always rejected.",
  status: "Run lifecycle status: closed, live, or announced.",
};

export const GLOSSARY_POLICY = {
  nullZeroPolicy:
    "Unknown or not applicable is JSON null and renders as —, never as a fabricated 0; 0 is reserved for a real measured zero such as a free-tier budget of $0 or a 0% meter.",
  pairedNullRules:
    "Paired-null rules: clock_basis is null iff wall_clock_hours is null; parallel_unit_label is null iff parallel_units is null; meter_used_percent non-null implies meter_kind non-null; value_usd and value_kind are null together.",
  budgetCostBasisRules:
    "Budget cost-basis rules: free-tier requires budget_usd == 0; paid-plan-price-unknown requires budget_usd == null; prepaid-subscription-fee and usd-api-cap require budget_usd > 0.",
  valueKindSemantics:
    "Value-kind semantics: measured-savings is measured or realized savings and is preferred for the headline value_usd; extrapolated-savings is projected; expected-claim is an expected or claim-ready estimate rather than received value; null covers missing or unspecified kinds.",
  meterSemantics:
    "Meter semantics: meter_used_percent is a 0–100 share of the quota named by meter_kind, and meter_window_minutes appears only when explicitly stated; percentages under different meter kinds or windows are not directly comparable.",
  qualificationTierPartition:
    "Qualification tiers platform-granted, legacy pre-grant, and invalid are mutually exclusive and partition all runs (legacy pre-grant = self-paid + none; invalid = neither valid platform grant nor valid legacy pre-grant, including missing standard_metrics). self-paid, none, and gifted are raw grant source tallies (subscription_grant_source) that overlap the tiers; gifted is always rejected and never qualifies.",
  ceilingScope:
    "API ceiling scope: the $200 ceiling applies only to runs with cost_basis usd-api-cap and is anchored to the highest frontier monthly OAuth subscription tier as of 2026-12-16. A run over the ceiling is rejected unless flagged legacy_over_ceiling: true as retained pre-ceiling evidence (legacy_over_ceiling exception); unflagged over-ceiling runs are surfaced separately.",
  docsLink: "docs/METRICS.md",
};
