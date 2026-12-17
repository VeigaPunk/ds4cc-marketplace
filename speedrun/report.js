// Deterministic dataset report, quality rubric scores and promotion gate.
// Pure ES module (no DOM, no fetch, no runtime builtins): browser port of the
// reference engine's `report.rs::build_report` and `experiment.rs::score_dataset`.

export const STANDARD_METRIC_FIELDS = [
  "cost_basis",
  "budget_usd",
  "wall_clock_hours",
  "clock_basis",
  "mode",
  "parallelization",
  "parallel_units",
  "parallel_unit_label",
  "meter_kind",
  "meter_used_percent",
  "meter_window_minutes",
  "tokens_total",
  "value_usd",
  "value_kind",
  "subscription_granted",
  "subscription_grant_source",
  "status",
];

export const METRIC_FIELD_LABELS = {
  cost_basis: "Cost basis",
  budget_usd: "Budget (USD)",
  wall_clock_hours: "Wall-clock hours",
  clock_basis: "Clock basis",
  mode: "Mode",
  parallelization: "Parallelization",
  parallel_units: "Parallel units",
  parallel_unit_label: "Parallel unit label",
  meter_kind: "Meter kind",
  meter_used_percent: "Meter used (%)",
  meter_window_minutes: "Meter window (minutes)",
  tokens_total: "Tokens total",
  value_usd: "Value (USD)",
  value_kind: "Value kind",
  subscription_granted: "Subscription granted",
  subscription_grant_source: "Grant source",
  status: "Status",
};

export const DEFAULT_WEIGHTS = {
  honesty: 20,
  completeness: 15,
  consistency: 15,
  compatibility: 15,
  ux: 15,
  tests: 12,
  docs: 8,
};

export const AXIS_LABELS = {
  honesty: "Honesty",
  completeness: "Completeness",
  consistency: "Consistency",
  compatibility: "Compatibility",
  ux: "UX",
  tests: "Tests",
  docs: "Docs",
};

export const AXIS_DESCRIPTIONS = {
  honesty: "grant and qualification truth, API ceiling, null pairs and bounds",
  completeness: "standard_metrics presence and documented evidence fill",
  consistency: "unique run ids, category/variant resolution and manifest linkage",
  compatibility: "active variant coverage, provider wildcard and taxonomy lifecycle",
  ux: "taxonomy metadata coverage and per-run display readiness",
  tests: "verification-readiness signals (ceiling anchor, rule parity, linkage)",
  docs: "metadata and qualification documentation coverage",
};

const COST_BASIS_KEYS = [
  "prepaid-subscription-fee",
  "usd-api-cap",
  "paid-plan-price-unknown",
  "free-tier",
];

const VALUE_KIND_KEYS = ["measured-savings", "extrapolated-savings", "expected-claim"];

const STATUS_KEYS = ["closed", "live", "announced"];

const CEILING_USD = 200;

export const CANONICAL_QUALIFICATION_RULE =
  "A run qualifies only when its subscription was granted by the platform itself — not gifted, borrowed, shared, or token-abused.";

const AXIS_NAMES = [
  "honesty",
  "completeness",
  "consistency",
  "compatibility",
  "ux",
  "tests",
  "docs",
];

const NON_NULLABLE_FIELDS = new Set([
  "cost_basis",
  "mode",
  "parallelization",
  "subscription_granted",
  "subscription_grant_source",
  "status",
]);

const isObject = (value) =>
  value !== null && typeof value === "object" && !Array.isArray(value);

const isPresent = (value) => value !== null && value !== undefined;

const isNonEmptyString = (value) =>
  typeof value === "string" && value.trim().length > 0;

const asArray = (value) => (Array.isArray(value) ? value : []);

const asObject = (value) => (isObject(value) ? value : {});

const hasOwn = (object, key) =>
  isObject(object) && Object.prototype.hasOwnProperty.call(object, key);

const getOwn = (object, key) => (hasOwn(object, key) ? object[key] : undefined);

const standardMetricsOf = (run) =>
  isObject(run) && isObject(run.standard_metrics) ? run.standard_metrics : null;

function sortedObjectFromMap(map) {
  return Object.fromEntries(
    Array.from(map.entries())
      .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0))
  );
}

function effectiveStatus(run) {
  const sm = standardMetricsOf(run);
  if (sm) return sm.status;
  return isObject(run) ? run.status : undefined;
}

function effectiveBudget(run) {
  const sm = standardMetricsOf(run);
  if (sm) return sm.budget_usd ?? null;
  return isObject(run) ? run.budget_usd ?? null : null;
}

function isContractedStatus(value) {
  return typeof value === "string" && STATUS_KEYS.includes(value);
}

function isContractedValueKind(value) {
  return typeof value === "string" && VALUE_KIND_KEYS.includes(value);
}

function isContractedCostBasis(value) {
  return typeof value === "string" && COST_BASIS_KEYS.includes(value);
}

function validPlatformGrant(run, sm) {
  return (
    sm.subscription_granted === true &&
    sm.subscription_grant_source === "platform" &&
    run.legacy_pre_grant_rule !== true &&
    run.not_a_grant !== true
  );
}

function validLegacyPreGrant(run, sm) {
  return (
    run.legacy_pre_grant_rule === true &&
    sm.subscription_granted === false &&
    (sm.subscription_grant_source === "self-paid" ||
      sm.subscription_grant_source === "none")
  );
}

function nonNullFieldCounts(runList) {
  const counts = Object.fromEntries(STANDARD_METRIC_FIELDS.map((field) => [field, 0]));
  for (const run of runList) {
    const sm = standardMetricsOf(run);
    if (!sm) continue;
    for (const field of STANDARD_METRIC_FIELDS) {
      if (NON_NULLABLE_FIELDS.has(field)) {
        // Non-nullable contract fields count whenever the block exists.
        counts[field] += 1;
      } else if (isPresent(sm[field])) {
        counts[field] += 1;
      }
    }
  }
  return counts;
}

function comparabilityNote(label, count, variantsWithRuns) {
  if (count === 0) {
    return `No runs yet in ${label}; nothing to compare.`;
  }
  if (variantsWithRuns <= 1) {
    return `Compare runs only within ${label} (${count} run(s), ${variantsWithRuns} variant(s) with runs); do not rank against other categories.`;
  }
  return `Compare runs only within ${label} (${count} run(s) across ${variantsWithRuns} variants with runs); variants are not interchangeable, and no cross-category ranking is valid.`;
}

export function buildReport(runs, taxonomy, manifest) {
  const runList = asArray(runs);
  const tax = asObject(taxonomy);
  const man = asObject(manifest);
  const categories = asObject(tax.categories);
  const categorySlugs = Object.keys(categories);

  let totalVariants = 0;
  for (const slug of categorySlugs) {
    totalVariants += Object.keys(asObject(categories[slug]?.variants)).length;
  }

  const categoryRunCounts = new Map();
  const categoryVariantCounts = new Map();
  for (const slug of categorySlugs) {
    categoryRunCounts.set(slug, 0);
    const variantCounts = new Map();
    for (const variantSlug of Object.keys(asObject(categories[slug]?.variants))) {
      variantCounts.set(variantSlug, 0);
    }
    categoryVariantCounts.set(slug, variantCounts);
  }
  for (const run of runList) {
    const category = (isObject(run) ? run.category : null) ?? "uncategorized";
    const variant =
      (isObject(run) ? run.category_variant : null) ?? "uncategorized";
    categoryRunCounts.set(category, (categoryRunCounts.get(category) || 0) + 1);
    if (!categoryVariantCounts.has(category)) {
      categoryVariantCounts.set(category, new Map());
    }
    const variantCounts = categoryVariantCounts.get(category);
    variantCounts.set(variant, (variantCounts.get(variant) || 0) + 1);
  }

  let variantsCovered = 0;
  for (const slug of categorySlugs) {
    const variants = asObject(categories[slug]?.variants);
    const variantCounts = categoryVariantCounts.get(slug);
    for (const variantSlug of Object.keys(variants)) {
      if ((variantCounts?.get(variantSlug) || 0) > 0) variantsCovered += 1;
    }
  }
  const categoriesCovered = categorySlugs.filter(
    (slug) => (categoryRunCounts.get(slug) || 0) > 0
  ).length;
  const runsWithStandardMetrics = runList.filter(
    (run) => standardMetricsOf(run) !== null
  ).length;

  const dataset = {
    runs: runList.length,
    categories: categorySlugs.length,
    variants: totalVariants,
    variants_covered: variantsCovered,
    coverage: {
      variants_covered: variantsCovered,
      variants_total: totalVariants,
      categories_covered: categoriesCovered,
      categories_total: categorySlugs.length,
      runs_with_standard_metrics: runsWithStandardMetrics,
    },
  };

  // Status counts.
  const statusCounts = { closed: 0, live: 0, announced: 0 };
  let statusMissing = 0;
  for (const run of runList) {
    const status = effectiveStatus(run);
    if (isContractedStatus(status)) {
      statusCounts[status] += 1;
    } else {
      statusMissing += 1;
    }
  }
  const statusCountsValue = {
    closed: statusCounts.closed,
    live: statusCounts.live,
    announced: statusCounts.announced,
  };
  if (statusMissing > 0) statusCountsValue.missing = statusMissing;

  // Category counts with labels and variant tallies.
  const sortedCategorySlugs = Array.from(categoryRunCounts.keys()).sort();
  const categoryCounts = Object.fromEntries(
    sortedCategorySlugs.map((slug) => {
      const meta = getOwn(categories, slug);
      const label = meta?.label ?? slug;
      const variantMap = categoryVariantCounts.get(slug) || new Map();
      const variants = sortedObjectFromMap(variantMap);
      return [
        slug,
        {
          label,
          count: categoryRunCounts.get(slug) || 0,
          variants,
        },
      ];
    })
  );

  // Budget classes and cost basis counts.
  let budgetNull = 0;
  let budgetZero = 0;
  let budgetPositive = 0;
  let budgetNegative = 0;
  const costBasisCounts = Object.fromEntries(
    COST_BASIS_KEYS.map((key) => [key, 0])
  );
  for (const run of runList) {
    const budget = effectiveBudget(run);
    if (!isPresent(budget)) {
      budgetNull += 1;
    } else if (budget === 0) {
      budgetZero += 1;
    } else if (budget > 0) {
      budgetPositive += 1;
    } else {
      budgetNegative += 1;
    }
    const sm = standardMetricsOf(run);
    if (sm && isContractedCostBasis(sm.cost_basis)) {
      costBasisCounts[sm.cost_basis] += 1;
    }
  }
  const budgetClasses = {
    null: budgetNull,
    zero: budgetZero,
    positive: budgetPositive,
  };
  if (budgetNegative > 0) budgetClasses.negative = budgetNegative;
  budgetClasses.cost_basis = Object.fromEntries(
    COST_BASIS_KEYS.map((key) => [key, costBasisCounts[key]])
  );

  // Qualification tiers: valid platform grant / valid legacy pre-grant / invalid
  // partition the runs; self_paid, none and gifted are raw source tallies.
  let platformGranted = 0;
  let legacyPreGrant = 0;
  let selfPaid = 0;
  let sourceNone = 0;
  let gifted = 0;
  let invalid = 0;
  for (const run of runList) {
    const sm = standardMetricsOf(run);
    if (sm) {
      switch (sm.subscription_grant_source) {
        case "self-paid":
          selfPaid += 1;
          break;
        case "none":
          sourceNone += 1;
          break;
        case "gifted":
          gifted += 1;
          break;
        default:
          break;
      }
      if (validPlatformGrant(run, sm)) {
        platformGranted += 1;
      } else if (validLegacyPreGrant(run, sm)) {
        legacyPreGrant += 1;
      } else {
        invalid += 1;
      }
    } else {
      invalid += 1;
    }
  }
  const qualification = {
    platform_granted: platformGranted,
    legacy_pre_grant: legacyPreGrant,
    self_paid: selfPaid,
    none: sourceNone,
    gifted,
    invalid,
  };

  // API ceiling status.
  const limits = isObject(man.limits) ? man.limits : null;
  const ceilingUsd = limits ? limits.api_run_ceiling_usd ?? null : null;
  let within = 0;
  let legacyOver = 0;
  let overUnflagged = 0;
  for (const run of runList) {
    const sm = standardMetricsOf(run);
    if (!sm) continue;
    if (sm.cost_basis !== "usd-api-cap") continue;
    const flaggedLegacyOver = isObject(run) && run.legacy_over_ceiling === true;
    let overCeiling;
    if (ceilingUsd !== null && isPresent(sm.budget_usd)) {
      overCeiling = sm.budget_usd > ceilingUsd;
    } else if (ceilingUsd !== null) {
      overCeiling = false;
    } else {
      overCeiling = true;
    }
    if (flaggedLegacyOver && overCeiling) {
      legacyOver += 1;
      continue;
    }
    if (isPresent(sm.budget_usd) && ceilingUsd !== null) {
      if (sm.budget_usd > ceilingUsd) {
        overUnflagged += 1;
      } else {
        within += 1;
      }
    }
  }
  const apiCeiling = {
    ceiling_usd: ceilingUsd,
    within,
    legacy_over: legacyOver,
    over_unflagged: overUnflagged,
  };

  // Non-null coverage for every standard_metrics field, in contract order.
  const fieldCounts = nonNullFieldCounts(runList);
  const nullCoverage = Object.fromEntries(
    STANDARD_METRIC_FIELDS.map((field) => [field, fieldCounts[field]])
  );

  // Value kind distribution (null includes missing standard_metrics/value_kind).
  const valueKindCounts = Object.fromEntries(
    VALUE_KIND_KEYS.map((key) => [key, 0])
  );
  let valueKindNull = 0;
  for (const run of runList) {
    const sm = standardMetricsOf(run);
    const kind = sm ? sm.value_kind : undefined;
    if (isContractedValueKind(kind)) {
      valueKindCounts[kind] += 1;
    } else {
      valueKindNull += 1;
    }
  }
  const valueKinds = Object.fromEntries(
    VALUE_KIND_KEYS.map((key) => [key, valueKindCounts[key]])
  );
  valueKinds.null = valueKindNull;

  // Comparability: per-category notes only; no flat cross-category ranking.
  const comparabilityCategories = Object.fromEntries(
    sortedCategorySlugs.map((slug) => {
      const meta = getOwn(categories, slug);
      const label = meta?.label ?? slug;
      const description = meta?.description ?? "";
      const variantMap = categoryVariantCounts.get(slug) || new Map();
      const variantsWithRuns = Array.from(variantMap.values()).filter(
        (count) => count > 0
      ).length;
      const variants = sortedObjectFromMap(variantMap);
      const count = categoryRunCounts.get(slug) || 0;
      return [
        slug,
        {
          label,
          description,
          count,
          variants,
          variants_with_runs: variantsWithRuns,
          note: comparabilityNote(label, count, variantsWithRuns),
        },
      ];
    })
  );
  const comparability = {
    flat_cross_category_ranking: false,
    note: "Comparisons are only valid within a category (and preferably the same variant); no flat cross-category ranking is emitted.",
    categories: comparabilityCategories,
  };

  return {
    dataset,
    status_counts: statusCountsValue,
    category_counts: categoryCounts,
    budget_classes: budgetClasses,
    qualification,
    api_ceiling: apiCeiling,
    standard_metrics_null_coverage: nullCoverage,
    value_kinds: valueKinds,
    comparability,
  };
}

// ---------------------------------------------------------------------------
// Quality rubric: experiment.rs::score_dataset

function ratio(passed, total) {
  if (total === 0) return 0;
  return passed / total;
}

function roundScore(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0;
  const clamped = Math.min(100, Math.max(0, value));
  return Math.round(clamped * 100) / 100;
}

function optF64Eq(left, right) {
  const leftNone = !isPresent(left);
  const rightNone = !isPresent(right);
  if (leftNone && rightNone) return true;
  if (leftNone || rightNone) return false;
  if (typeof left !== "number" || typeof right !== "number") return false;
  return Math.abs(left - right) <= 1e-9;
}

function nonnegativeOrNull(value) {
  if (!isPresent(value)) return true;
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function positiveOrNull(value) {
  if (!isPresent(value)) return true;
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}

function percentInRangeOrNull(value) {
  if (!isPresent(value)) return true;
  return (
    typeof value === "number" &&
    Number.isFinite(value) &&
    value >= 0 &&
    value <= 100
  );
}

function grantHonest(run, sm) {
  if (sm.subscription_grant_source === "gifted") return false;
  if (run.legacy_pre_grant_rule === true) {
    return (
      sm.subscription_granted === false &&
      (sm.subscription_grant_source === "self-paid" ||
        sm.subscription_grant_source === "none")
    );
  }
  return (
    sm.subscription_granted === true &&
    sm.subscription_grant_source === "platform"
  );
}

function notAGrantHonest(run, sm) {
  return !(
    run.not_a_grant === true &&
    sm.subscription_granted === true &&
    sm.subscription_grant_source === "platform"
  );
}

function budgetRuleOk(sm) {
  switch (sm.cost_basis) {
    case "free-tier":
      return sm.budget_usd === 0;
    case "paid-plan-price-unknown":
      return !isPresent(sm.budget_usd);
    case "prepaid-subscription-fee":
    case "usd-api-cap":
      return (
        typeof sm.budget_usd === "number" &&
        Number.isFinite(sm.budget_usd) &&
        sm.budget_usd > 0
      );
    default:
      return false;
  }
}

function finishedClockOk(sm) {
  if (sm.status === "closed") return true;
  return !isPresent(sm.wall_clock_hours);
}

function boundsOk(sm) {
  return (
    nonnegativeOrNull(sm.budget_usd) &&
    nonnegativeOrNull(sm.wall_clock_hours) &&
    positiveOrNull(sm.parallel_units) &&
    percentInRangeOrNull(sm.meter_used_percent) &&
    positiveOrNull(sm.meter_window_minutes) &&
    nonnegativeOrNull(sm.tokens_total) &&
    nonnegativeOrNull(sm.value_usd)
  );
}

function ceilingRuleOk(run, sm, ceiling) {
  if (sm.cost_basis === "usd-api-cap") {
    if (isPresent(sm.budget_usd)) {
      const budget = sm.budget_usd;
      if (
        typeof budget === "number" &&
        Number.isFinite(budget) &&
        budget > ceiling &&
        run.legacy_over_ceiling !== true
      ) {
        return false;
      }
    }
  }
  if (run.legacy_over_ceiling === true) {
    if (sm.cost_basis !== "usd-api-cap") return false;
    const budget = sm.budget_usd;
    if (
      !(
        isPresent(budget) &&
        typeof budget === "number" &&
        Number.isFinite(budget) &&
        budget > ceiling
      )
    ) {
      return false;
    }
  }
  return true;
}

function smEvidenceFilled(sm) {
  let filled = 0;
  const fields = [
    "budget_usd",
    "wall_clock_hours",
    "clock_basis",
    "parallel_units",
    "parallel_unit_label",
    "meter_kind",
    "meter_used_percent",
    "meter_window_minutes",
    "tokens_total",
    "value_usd",
    "value_kind",
  ];
  for (const field of fields) {
    if (isPresent(sm[field])) filled += 1;
  }
  return filled;
}

function limitsOf(manifest) {
  return isObject(manifest.limits) ? manifest.limits : null;
}

function ceilingAnchorOk(limits) {
  if (!limits) return false;
  const ceiling = limits.api_run_ceiling_usd;
  return (
    typeof ceiling === "number" &&
    Number.isFinite(ceiling) &&
    Math.abs(ceiling - CEILING_USD) < 1e-9
  );
}

function ceilingBasisOk(limits) {
  return Boolean(limits) && isNonEmptyString(limits.api_run_ceiling_basis);
}

function honestyScore(runs, manifest) {
  let passed = 0;
  let total = 0;
  const limits = limitsOf(manifest);

  total += 1;
  if (ceilingAnchorOk(limits)) passed += 1;
  total += 1;
  if (ceilingBasisOk(limits)) passed += 1;

  let ceiling = CEILING_USD;
  if (limits) {
    const candidate = limits.api_run_ceiling_usd;
    if (
      typeof candidate === "number" &&
      Number.isFinite(candidate) &&
      candidate > 0
    ) {
      ceiling = candidate;
    }
  }

  for (const run of runs) {
    const sm = standardMetricsOf(run);
    if (!sm) {
      total += 13;
      continue;
    }
    const checks = [
      grantHonest(run, sm),
      notAGrantHonest(run, sm),
      !isPresent(sm.wall_clock_hours) === !isPresent(sm.clock_basis),
      !isPresent(sm.parallel_units) === !isPresent(sm.parallel_unit_label),
      !isPresent(sm.value_usd) === !isPresent(sm.value_kind),
      !(isPresent(sm.meter_used_percent) && !isPresent(sm.meter_kind)),
      budgetRuleOk(sm),
      optF64Eq(run.budget_usd, sm.budget_usd),
      sm.status != null && run.status === sm.status,
      finishedClockOk(sm),
      boundsOk(sm),
      isNonEmptyString(sm.parallelization),
      ceilingRuleOk(run, sm, ceiling),
    ];
    total += checks.length;
    for (const ok of checks) {
      if (ok) passed += 1;
    }
  }
  return ratio(passed, total) * 100;
}

function completenessScore(runs, taxonomy, manifest) {
  const smPresent = runs.filter((run) => standardMetricsOf(run) !== null).length;
  const smPresence = ratio(smPresent, runs.length);

  let filled = 0;
  let slots = 0;
  for (const run of runs) {
    slots += 11;
    const sm = standardMetricsOf(run);
    if (sm) filled += smEvidenceFilled(sm);
  }
  const evidence = ratio(filled, slots);

  const manifestChecks = [
    isNonEmptyString(manifest.schema),
    manifest.provider === "*",
    isObject(manifest.limits),
    qualificationMatches(taxonomy, manifest),
    asArray(manifest.runs).length > 0,
  ];
  const manifestCoverage =
    manifestChecks.filter(Boolean).length / manifestChecks.length;

  return (
    (0.5 * smPresence + 0.3 * evidence + 0.2 * manifestCoverage) * 100
  );
}

function runResolves(taxonomy, run) {
  if (!isObject(run)) return false;
  const category = run.category;
  const variant = run.category_variant;
  if (category == null || variant == null) return false;
  const categories = asObject(taxonomy.categories);
  const cat = getOwn(categories, category);
  if (!isObject(cat)) return false;
  return hasOwn(asObject(cat.variants), variant);
}

function manifestLinkScore(runs, manifest) {
  const manifestRuns = asArray(manifest.runs);
  if (runs.length === 0 || manifestRuns.length === 0) return 0;
  const checks = [];
  checks.push(manifestRuns.length === runs.length);
  const uniquePaths = new Set(
    manifestRuns.filter((entry) => isNonEmptyString(entry))
  );
  checks.push(uniquePaths.size === manifestRuns.length);
  const ids = new Set(runs.map((run) => (isObject(run) ? run.id : undefined)));
  if (isPresent(manifest.featured_run_id)) {
    checks.push(ids.has(manifest.featured_run_id));
  }
  if (isPresent(manifest.live_strip_run_id)) {
    checks.push(ids.has(manifest.live_strip_run_id));
  }
  return checks.filter(Boolean).length / checks.length;
}

function consistencyScore(runs, taxonomy, manifest) {
  const seen = new Set();
  let uniqueIds = 0;
  for (const run of runs) {
    const id = isObject(run) && typeof run.id === "string" ? run.id : "";
    if (id.trim() !== "" && !seen.has(id)) {
      seen.add(id);
      uniqueIds += 1;
    }
  }
  const idScore = ratio(uniqueIds, runs.length);
  const resolved = runs.filter((run) => runResolves(taxonomy, run)).length;
  const resolution = ratio(resolved, runs.length);
  const manifestLink = manifestLinkScore(runs, manifest);
  return (0.4 * idScore + 0.4 * resolution + 0.2 * manifestLink) * 100;
}

function taxonomySlugs(taxonomy) {
  const slugs = [];
  const categories = asObject(taxonomy.categories);
  for (const [categorySlug, category] of Object.entries(categories)) {
    slugs.push(categorySlug);
    for (const alias of asArray(category?.aliases)) slugs.push(alias);
    const variants = asObject(category?.variants);
    for (const [variantSlug, variant] of Object.entries(variants)) {
      slugs.push(variantSlug);
      for (const alias of asArray(variant?.aliases)) slugs.push(alias);
    }
  }
  return slugs;
}

function taxonomyDuplicateFree(taxonomy) {
  const slugs = taxonomySlugs(taxonomy);
  if (slugs.length === 0) return false;
  return new Set(slugs).size === slugs.length;
}

function activeVariantCoverage(runs, taxonomy) {
  let total = 0;
  let covered = 0;
  const categories = asObject(taxonomy.categories);
  for (const [categorySlug, category] of Object.entries(categories)) {
    const variants = asObject(category?.variants);
    for (const [variantSlug, variant] of Object.entries(variants)) {
      if (variant?.status !== "active") continue;
      total += 1;
      const hasRun = runs.some(
        (run) =>
          isObject(run) &&
          run.category === categorySlug &&
          run.category_variant === variantSlug
      );
      if (hasRun) covered += 1;
    }
  }
  return ratio(covered, total);
}

function activeRunReferences(runs, taxonomy) {
  const categories = asObject(taxonomy.categories);
  let passed = 0;
  for (const run of runs) {
    if (!isObject(run)) continue;
    const categorySlug = run.category;
    const variantSlug = run.category_variant;
    let active = false;
    if (categorySlug != null && variantSlug != null) {
      const category = getOwn(categories, categorySlug);
      if (isObject(category)) {
        const variant = getOwn(asObject(category.variants), variantSlug);
        if (isObject(variant)) {
          active =
            category.status === "active" && variant.status === "active";
        }
      }
    }
    if (active) passed += 1;
  }
  return ratio(passed, runs.length);
}

function wildcardOk(runs, taxonomy, manifest) {
  return (
    taxonomy.provider === "*" &&
    (manifest.provider == null || manifest.provider === "*") &&
    runs.every(
      (run) => !isObject(run) || run.provider == null || run.provider === "*"
    )
  );
}

function deprecatedMetaOk(deprecatedAt, reason) {
  return isNonEmptyString(deprecatedAt) && isNonEmptyString(reason);
}

function lifecycleScore(runs, taxonomy) {
  const categories = asObject(taxonomy.categories);
  let passed = 0;
  let total = 0;
  total += 1;
  if (Object.keys(categories).length > 0) passed += 1;
  for (const [categorySlug, category] of Object.entries(categories)) {
    const variants = asObject(category?.variants);
    if (category?.status === "active") {
      total += 1;
      if (
        Object.values(variants).some((variant) => variant?.status === "active")
      ) {
        passed += 1;
      }
    } else {
      total += 1;
      const used = runs.some(
        (run) => isObject(run) && run.category === categorySlug
      );
      if (!used) passed += 1;
    }
    if (category?.status === "deprecated") {
      total += 1;
      if (
        deprecatedMetaOk(category.deprecated_at, category.deprecation_reason)
      ) {
        passed += 1;
      }
    }
    if (isPresent(category?.replaced_by)) {
      total += 1;
      if (hasOwn(categories, category.replaced_by)) passed += 1;
    }
    for (const [variantSlug, variant] of Object.entries(variants)) {
      if (variant?.status !== "active") {
        total += 1;
        const used = runs.some(
          (run) =>
            isObject(run) &&
            run.category === categorySlug &&
            run.category_variant === variantSlug
        );
        if (!used) passed += 1;
      }
      if (variant?.status === "deprecated") {
        total += 1;
        if (deprecatedMetaOk(variant.deprecated_at, variant.deprecation_reason)) {
          passed += 1;
        }
      }
      if (isPresent(variant?.replaced_by)) {
        total += 1;
        if (hasOwn(variants, variant.replaced_by)) passed += 1;
      }
    }
  }
  return ratio(passed, total);
}

function compatibilityScore(runs, taxonomy, manifest) {
  const coverage = activeVariantCoverage(runs, taxonomy);
  const activeRefs = activeRunReferences(runs, taxonomy);
  const duplicateFree = taxonomyDuplicateFree(taxonomy) ? 1 : 0;
  const wildcard = wildcardOk(runs, taxonomy, manifest) ? 1 : 0;
  const lifecycle = lifecycleScore(runs, taxonomy);
  return (
    (0.3 * coverage +
      0.25 * activeRefs +
      0.2 * duplicateFree +
      0.15 * wildcard +
      0.1 * lifecycle) *
    100
  );
}

function taxonomyMetadataCoverage(taxonomy) {
  const categories = asObject(taxonomy.categories);
  let passed = 0;
  let total = 0;
  for (const category of Object.values(categories)) {
    total += 2;
    if (isNonEmptyString(category?.label)) passed += 1;
    if (isNonEmptyString(category?.description)) passed += 1;
    for (const variant of Object.values(asObject(category?.variants))) {
      total += 2;
      if (isNonEmptyString(variant?.label)) passed += 1;
      if (isNonEmptyString(variant?.description)) passed += 1;
    }
  }
  return ratio(passed, total);
}

function uxScore(runs, taxonomy) {
  const entryCoverage = taxonomyMetadataCoverage(taxonomy);
  const categories = asObject(taxonomy.categories);
  let passed = 0;
  let total = 0;
  for (const run of runs) {
    total += 4;
    const hasSlugs =
      isNonEmptyString(run?.category) &&
      isNonEmptyString(run?.category_variant);
    const sm = standardMetricsOf(run);
    const hasSm = sm !== null;
    const hasParallel = sm !== null && isNonEmptyString(sm.parallelization);
    let labelsOk = false;
    if (
      isObject(run) &&
      run.category != null &&
      run.category_variant != null
    ) {
      const category = getOwn(categories, run.category);
      if (isObject(category)) {
        if (
          isNonEmptyString(category.label) &&
          isNonEmptyString(category.description)
        ) {
          const variant = getOwn(
            asObject(category.variants),
            run.category_variant
          );
          if (isObject(variant)) {
            labelsOk =
              isNonEmptyString(variant.label) &&
              isNonEmptyString(variant.description);
          }
        }
      }
    }
    for (const ok of [hasSlugs, hasSm, hasParallel, labelsOk]) {
      if (ok) passed += 1;
    }
  }
  const runCoverage = ratio(passed, total);
  return (0.5 * entryCoverage + 0.5 * runCoverage) * 100;
}

function normalizeWs(value) {
  if (typeof value !== "string") return "";
  const trimmed = value.trim();
  if (trimmed === "") return "";
  return trimmed.split(/\s+/).join(" ");
}

function qualificationMatches(taxonomy, manifest) {
  if (typeof manifest.qualification !== "string") return false;
  if (manifest.qualification.trim() === "") return false;
  const taxQualification =
    typeof taxonomy.qualification === "string" ? taxonomy.qualification : "";
  return normalizeWs(manifest.qualification) === normalizeWs(taxQualification);
}

export function qualificationMentionsRule(text) {
  return normalizeWs(text) === CANONICAL_QUALIFICATION_RULE;
}

function testsScore(runs, taxonomy, manifest) {
  let passed = 0;
  let total = 0;
  const limits = limitsOf(manifest);

  total += 1;
  if (ceilingAnchorOk(limits)) passed += 1;
  total += 1;
  if (ceilingBasisOk(limits)) passed += 1;
  total += 1;
  if (qualificationMatches(taxonomy, manifest)) passed += 1;
  total += 1;
  if (
    typeof taxonomy.qualification === "string" &&
    qualificationMentionsRule(taxonomy.qualification)
  ) {
    passed += 1;
  }
  total += 1;
  if (
    runs.length > 0 &&
    runs.every((run) => standardMetricsOf(run) !== null)
  ) {
    passed += 1;
  }
  total += 1;
  if (
    runs.length > 0 &&
    runs.every((run) => {
      const sm = standardMetricsOf(run);
      return (
        sm !== null &&
        sm.status != null &&
        isObject(run) &&
        run.status === sm.status
      );
    })
  ) {
    passed += 1;
  }
  total += 1;
  if (runs.length > 0 && runs.every((run) => runResolves(taxonomy, run))) {
    passed += 1;
  }
  total += 1;
  if (taxonomyDuplicateFree(taxonomy)) passed += 1;
  total += 1;
  if (
    runs.length > 0 &&
    asArray(manifest.runs).length === runs.length &&
    asArray(manifest.runs).every((entry) => isNonEmptyString(entry))
  ) {
    passed += 1;
  }
  return ratio(passed, total) * 100;
}

function docsScore(runs, taxonomy, manifest) {
  const rules = isObject(manifest.rules) ? manifest.rules : null;
  const rulesQualification =
    rules && typeof rules.qualification === "string"
      ? rules.qualification
      : null;
  let rulesQualificationOk = true;
  if (rulesQualification !== null) {
    const taxQualification =
      typeof taxonomy.qualification === "string"
        ? taxonomy.qualification
        : "";
    rulesQualificationOk =
      rulesQualification.trim() !== "" &&
      normalizeWs(rulesQualification) === normalizeWs(taxQualification);
  }
  const taxQualification =
    typeof taxonomy.qualification === "string" ? taxonomy.qualification : "";
  const limits = limitsOf(manifest);
  const binaryChecks = [
    taxonomy.schema === "speedrun.categories/1",
    taxonomy.provider === "*",
    isNonEmptyString(taxQualification) &&
      qualificationMentionsRule(taxQualification),
    isNonEmptyString(manifest.schema),
    qualificationMatches(taxonomy, manifest),
    rulesQualificationOk,
    Boolean(limits) && isNonEmptyString(limits.api_run_ceiling_basis),
  ];
  const passed = binaryChecks.filter(Boolean).length;
  const entryCoverage = taxonomyMetadataCoverage(taxonomy);
  const total = binaryChecks.length + 1;
  return ((passed + entryCoverage) / total) * 100;
}

export function scoreDataset(runs, taxonomy, manifest, weights) {
  const runList = asArray(runs);
  const tax = asObject(taxonomy);
  const man = asObject(manifest);
  const activeWeights = weights == null ? DEFAULT_WEIGHTS : weights;

  const rawScores = {
    honesty: honestyScore(runList, man),
    completeness: completenessScore(runList, tax, man),
    consistency: consistencyScore(runList, tax, man),
    compatibility: compatibilityScore(runList, tax, man),
    ux: uxScore(runList, tax),
    tests: testsScore(runList, tax, man),
    docs: docsScore(runList, tax, man),
  };

  const axisScores = {};
  for (const axis of AXIS_NAMES) {
    axisScores[axis] = roundScore(rawScores[axis]);
  }

  let weighted = 0;
  let weightSum = 0;
  for (const axis of AXIS_NAMES) {
    const score = axisScores[axis] ?? 0;
    const rawWeight = isObject(activeWeights)
      ? activeWeights[axis]
      : undefined;
    const weight =
      typeof rawWeight === "number" && Number.isFinite(rawWeight) && rawWeight > 0
        ? rawWeight
        : 0;
    if (weight > 0) {
      weighted += score * weight;
      weightSum += weight;
    }
  }
  const total = weightSum > 0 ? roundScore(weighted / weightSum) : 0;

  const axes = {};
  for (const axis of [...AXIS_NAMES].sort()) {
    axes[axis] = axisScores[axis];
  }
  return { axes, total };
}

function hasAxisRegression(before, after) {
  if (!isObject(before) || !isObject(after)) return false;
  const beforeAxes = before.axes;
  const afterAxes = after.axes;
  if (!isObject(beforeAxes) || !isObject(afterAxes)) return false;
  for (const key of Object.keys(beforeAxes)) {
    const beforeValue = beforeAxes[key];
    if (typeof beforeValue !== "number" || !Number.isFinite(beforeValue)) {
      continue;
    }
    const afterValue = afterAxes[key];
    if (typeof afterValue !== "number" || !Number.isFinite(afterValue)) {
      return true;
    }
    if (afterValue < beforeValue - 1e-9) return true;
  }
  return false;
}

function hasBlockingErrors(value) {
  if (!isObject(value)) return false;
  const errors = value.errors;
  if (typeof errors === "number") return errors > 0;
  if (Array.isArray(errors)) return errors.length > 0;
  if (typeof errors === "boolean") return errors;
  return false;
}

export function gateCandidate(before, after) {
  const beforeTotal = isObject(before) ? before.total : undefined;
  const afterTotal = isObject(after) ? after.total : undefined;
  if (typeof beforeTotal !== "number" || !Number.isFinite(beforeTotal)) {
    return false;
  }
  if (typeof afterTotal !== "number" || !Number.isFinite(afterTotal)) {
    return false;
  }
  if (afterTotal <= beforeTotal) return false;
  if (hasAxisRegression(before, after)) return false;
  return !hasBlockingErrors(after);
}
