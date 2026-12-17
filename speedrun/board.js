// Pure standard-metrics formatting, taxonomy filters and deep-link helpers.
// No DOM or network access: imported by main.js and testable directly in Node.

const DASH = "—";

const CLOCK_BASIS_LABELS = {
  "declared-window": "declared window",
  "goal-clock": "goal clock",
  "session-elapsed": "session elapsed",
  "measured-at-close": "measured close",
  "self-reported-estimate": "self-reported",
};

const PARALLEL_LABELS = {
  "concurrent-agents": "agents",
  peers: "peers",
  "l1-seats": "L1 seats",
  satellites: "satellites",
};

const METER_LABELS = {
  "subscription-burn": "subscription burn",
  "weekly-quota": "weekly quota",
  "monthly-included": "monthly included",
  "weekly-credits": "weekly credits",
  "api-budget": "API budget",
  "free-quota": "free quota",
};

const VALUE_LABELS = {
  "measured-savings": "measured",
  "extrapolated-savings": "projected",
  "expected-claim": "expected claim",
};

function toNumber(value) {
  if (value == null || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function trimNumber(n, decimals = 2) {
  return String(Number(n.toFixed(decimals)));
}

function formatUsd(n) {
  const value = toNumber(n);
  if (value === null) return null;
  const rounded = Number(value.toFixed(2));
  return `$${rounded.toLocaleString("en-US")}`;
}

function formatHours(h) {
  const n = toNumber(h);
  if (n === null) return null;
  if (Number.isInteger(n) && n >= 2) return `${n}h`;
  return `${trimNumber(n, 2)}h`;
}

function formatPercent(p) {
  const n = toNumber(p);
  if (n === null) return null;
  if (Number.isInteger(n)) return `${n}%`;
  return `${trimNumber(n, 2)}%`;
}

function standardMetricsOf(run) {
  if (!run || typeof run !== "object") return {};
  return run.standard_metrics && typeof run.standard_metrics === "object"
    ? run.standard_metrics
    : run;
}

function categoriesMap(taxonomy) {
  if (!taxonomy || typeof taxonomy !== "object") return {};
  return taxonomy.categories && typeof taxonomy.categories === "object"
    ? taxonomy.categories
    : {};
}

function isActiveEntry(meta) {
  return !!meta && (meta.status ?? "active") === "active";
}

function activeCategoryEntries(taxonomy) {
  return Object.entries(categoriesMap(taxonomy)).filter(([, meta]) => isActiveEntry(meta));
}

function activeVariantEntries(categoryMeta) {
  const variants = categoryMeta?.variants;
  if (!variants || typeof variants !== "object") return [];
  return Object.entries(variants).filter(([, meta]) => isActiveEntry(meta));
}

function findCategory(taxonomy, slug) {
  if (!slug) return null;
  const active = activeCategoryEntries(taxonomy);
  for (const [cslug, meta] of active) {
    if (cslug === slug) return { slug: cslug, meta };
  }
  for (const [cslug, meta] of active) {
    if (Array.isArray(meta.aliases) && meta.aliases.includes(slug)) {
      return { slug: cslug, meta };
    }
  }
  return null;
}

function lookupVariant(entries, slug) {
  if (!slug) return null;
  for (const [vslug, meta] of entries) {
    if (vslug === slug) return { slug: vslug, meta };
  }
  for (const [vslug, meta] of entries) {
    if (Array.isArray(meta.aliases) && meta.aliases.includes(slug)) {
      return { slug: vslug, meta };
    }
  }
  return null;
}

function findVariant(taxonomy, categorySlug, variantSlug) {
  if (!variantSlug) return null;
  const categories = categoriesMap(taxonomy);
  if (categorySlug) {
    const cat = findCategory(taxonomy, categorySlug);
    if (!cat) return null;
    const found = lookupVariant(activeVariantEntries(cat.meta), variantSlug);
    return found ? { category: cat.slug, slug: found.slug, meta: found.meta } : null;
  }
  for (const [cslug, cmeta] of Object.entries(categories)) {
    if (!isActiveEntry(cmeta)) continue;
    const found = lookupVariant(activeVariantEntries(cmeta), variantSlug);
    if (found) return { category: cslug, slug: found.slug, meta: found.meta };
  }
  return null;
}

function resolveCategorySlug(taxonomy, slug) {
  if (!slug) return "";
  if (!taxonomy) return String(slug);
  const found = findCategory(taxonomy, slug);
  return found ? found.slug : "";
}

function resolveVariantSlug(taxonomy, categorySlug, variantSlug) {
  if (!variantSlug) return "";
  if (!taxonomy) return String(variantSlug);
  const found = findVariant(taxonomy, categorySlug || "", variantSlug);
  return found ? found.slug : "";
}

export function categoryLabel(...args) {
  const taxonomy = args.find((a) => a && typeof a === "object" && a.categories);
  const slug = args.find((a) => typeof a === "string" && a);
  if (!slug) return DASH;
  const found = findCategory(taxonomy, slug);
  return found?.meta?.label || slug || DASH;
}

export function variantLabel(...args) {
  const taxonomy = args.find((a) => a && typeof a === "object" && a.categories);
  const slugs = args.filter((a) => typeof a === "string" && a);
  if (!slugs.length) return DASH;
  const [first, second] = slugs;
  if (second === undefined) {
    const found = findVariant(taxonomy, "", first);
    return found?.meta?.label || found?.slug || first || DASH;
  }
  const found =
    findVariant(taxonomy, first, second) || findVariant(taxonomy, second, first);
  if (found) return found.meta?.label || found.slug;
  if (findCategory(taxonomy, first)) return second || DASH;
  if (findCategory(taxonomy, second)) return first || DASH;
  return second || first || DASH;
}

export function formatBudgetCell(run) {
  const sm = standardMetricsOf(run);
  const basis = sm.cost_basis;
  const legacy = run?.legacy_over_ceiling === true || sm.legacy_over_ceiling === true;
  const budget = toNumber(sm.budget_usd);
  if (!basis) return DASH;
  switch (basis) {
    case "free-tier":
      return budget === null ? DASH : "$0 · free tier";
    case "prepaid-subscription-fee": {
      if (budget === null || budget <= 0) return DASH;
      return `${formatUsd(budget)} · prepaid sub`;
    }
    case "usd-api-cap": {
      if (budget === null || budget <= 0) return DASH;
      return `${formatUsd(budget)} · API cap${legacy ? " · over ceiling (legacy)" : ""}`;
    }
    case "paid-plan-price-unknown":
      return "paid plan · price n/a";
    default:
      return DASH;
  }
}

export function formatClockCell(run) {
  const sm = standardMetricsOf(run);
  const hours = formatHours(sm.wall_clock_hours);
  if (!hours) return DASH;
  const basis = CLOCK_BASIS_LABELS[sm.clock_basis];
  return basis ? `${hours} · ${basis}` : hours;
}

export function formatParallelCell(run) {
  const sm = standardMetricsOf(run);
  const units = toNumber(sm.parallel_units);
  if (units === null || units <= 0) return DASH;
  const label = PARALLEL_LABELS[sm.parallel_unit_label];
  return label ? `${trimNumber(units)} ${label}` : `${trimNumber(units)}`;
}

export function formatMeterCell(run) {
  const sm = standardMetricsOf(run);
  const kind = sm.meter_kind;
  if (!kind) return DASH;
  const label = METER_LABELS[kind] || String(kind);
  const percent = formatPercent(sm.meter_used_percent);
  return percent ? `${label} · ${percent}` : label;
}

export function formatValueCell(run) {
  const sm = standardMetricsOf(run);
  const usd = formatUsd(sm.value_usd);
  if (!usd) return DASH;
  const label = VALUE_LABELS[sm.value_kind];
  return label ? `${usd} · ${label}` : usd;
}

const STATUS_FILTERS = [
  { slug: "closed", label: "Closed" },
  { slug: "live", label: "Live" },
  { slug: "announced", label: "Announced" },
];

const QUALIFICATION_FILTERS = [
  { slug: "platform-granted", label: "Platform-granted" },
  { slug: "legacy-pre-grant", label: "Legacy pre-grant" },
];

const STATUS_SLUGS = new Set(STATUS_FILTERS.map((item) => item.slug));
const QUALIFICATION_SLUGS = new Set(QUALIFICATION_FILTERS.map((item) => item.slug));

function grantSourceOf(run) {
  const sm = run?.standard_metrics || {};
  return sm.subscription_grant_source ?? run?.subscription_grant_source;
}

export function qualificationOf(run) {
  const sm = run?.standard_metrics || {};
  const granted = sm.subscription_granted ?? run?.subscription_granted;
  const source = grantSourceOf(run);
  return granted === true && source === "platform" ? "platform-granted" : "legacy-pre-grant";
}

export function isLegacyEvidenceRun(run) {
  if (!run) return false;
  if (run.legacy_pre_grant_rule === true) return true;
  const source = grantSourceOf(run);
  return source != null && source !== "" && source !== "platform";
}

/**
 * Allow only http(s) URLs or relative paths. Reject control characters,
 * protocol-relative URLs (including compacted whitespace forms), backslashes
 * and every other scheme.
 */
export function safeHref(url) {
  const raw = String(url ?? "").trim();
  if (!raw) return "#";
  if (/[\u0000-\u001f\u007f-\u009f]/.test(raw)) return "#";
  const compact = raw.replace(/\s+/g, "");
  if (compact.startsWith("//")) return "#";
  if (/^https?:\/\//i.test(compact)) {
    return /^https?:\/\//i.test(raw) ? raw : "#";
  }
  if (/^[a-z][a-z0-9+.-]*:/i.test(compact)) return "#";
  if (raw.includes("\\")) return "#";
  return raw;
}

export function boardFilters(taxonomy, runs = []) {
  const list = Array.isArray(runs) ? runs.filter(Boolean) : [];
  const categoryCounts = new Map();
  const variantCounts = new Map();
  const statusCounts = new Map(STATUS_FILTERS.map((item) => [item.slug, 0]));
  const qualificationCounts = new Map(QUALIFICATION_FILTERS.map((item) => [item.slug, 0]));
  for (const run of list) {
    const cat = resolveCategorySlug(taxonomy, run?.category);
    const rawVariant = run?.category_variant || "";
    const variant = resolveVariantSlug(taxonomy, cat, rawVariant);
    if (cat && (!rawVariant || variant)) {
      categoryCounts.set(cat, (categoryCounts.get(cat) || 0) + 1);
    }
    if (cat && variant) {
      const key = `${cat}\u0000${variant}`;
      variantCounts.set(key, (variantCounts.get(key) || 0) + 1);
    }
    if (statusCounts.has(run?.status)) {
      statusCounts.set(run.status, statusCounts.get(run.status) + 1);
    }
    const qualification = qualificationOf(run);
    if (qualificationCounts.has(qualification)) {
      qualificationCounts.set(qualification, qualificationCounts.get(qualification) + 1);
    }
  }
  const orderedCategories = activeCategoryEntries(taxonomy).sort((a, b) => {
    const orderDiff = Number(a[1]?.order ?? 0) - Number(b[1]?.order ?? 0);
    return orderDiff || a[0].localeCompare(b[0]);
  });
  const categoryRows = [];
  const variantRows = [];
  for (const [slug, meta] of orderedCategories) {
    categoryRows.push({
      slug,
      label: meta.label || slug,
      count: categoryCounts.get(slug) || 0,
    });
    const orderedVariants = activeVariantEntries(meta).sort((a, b) => {
      const orderDiff = Number(a[1]?.order ?? 0) - Number(b[1]?.order ?? 0);
      return orderDiff || a[0].localeCompare(b[0]);
    });
    for (const [vslug, vmeta] of orderedVariants) {
      variantRows.push({
        slug: vslug,
        label: vmeta.label || vslug,
        category: slug,
        count: variantCounts.get(`${slug}\u0000${vslug}`) || 0,
      });
    }
  }
  return {
    categories: categoryRows,
    variants: variantRows,
    statuses: STATUS_FILTERS.map((item) => ({
      slug: item.slug,
      label: item.label,
      count: statusCounts.get(item.slug) || 0,
    })),
    qualifications: QUALIFICATION_FILTERS.map((item) => ({
      slug: item.slug,
      label: item.label,
      count: qualificationCounts.get(item.slug) || 0,
    })),
  };
}

export function matchRun(run, filter = {}) {
  if (!run) return false;
  const category = filter?.category || "";
  const variant = filter?.variant || "";
  const status = filter?.status || "";
  const qualificationFilter = filter?.qualification || "";
  if (category && run.category !== category) return false;
  if (variant && run.category_variant !== variant) return false;
  if (status && run.status !== status) return false;
  if (qualificationFilter) {
    const qualification =
      typeof run.qualification === "string" && run.qualification !== ""
        ? run.qualification
        : qualificationOf(run);
    if (qualification !== qualificationFilter) return false;
  }
  return true;
}

export function parseBoardHash(hash, taxonomy) {
  const empty = { category: "", variant: "", status: "", qualification: "" };
  const text = String(hash ?? "");
  const hashIndex = text.indexOf("#");
  const raw = hashIndex >= 0 ? text.slice(hashIndex + 1) : text;
  if (raw !== "board" && !raw.startsWith("board?")) {
    return empty;
  }
  const query = raw.startsWith("board?") ? raw.slice("board?".length) : "";
  const params = new URLSearchParams(query);
  let category = params.get("category") || "";
  let variant = params.get("variant") || "";

  if (taxonomy) {
    const cat = findCategory(taxonomy, category);
    category = cat ? cat.slug : "";
    if (variant) {
      const found = findVariant(taxonomy, category, variant);
      if (found && (!category || found.category === category)) {
        variant = found.slug;
      } else {
        variant = "";
      }
    }
  } else {
    const slugPattern = /^[a-z][a-z0-9-]*$/;
    category = slugPattern.test(category) ? category : "";
    variant = slugPattern.test(variant) ? variant : "";
  }
  const rawStatus = params.get("status") || "";
  const status = STATUS_SLUGS.has(rawStatus) ? rawStatus : "";
  const rawQualification = params.get("qualification") || "";
  const qualification = QUALIFICATION_SLUGS.has(rawQualification) ? rawQualification : "";
  return { category, variant, status, qualification };
}

export function serializeBoardHash(filter = {}) {
  const category = filter?.category || "";
  const variant = filter?.variant || "";
  const status = filter?.status || "";
  const qualification = filter?.qualification || "";
  if (!category && !variant && !status && !qualification) return "#board";
  const params = new URLSearchParams();
  if (category) params.set("category", category);
  if (variant) params.set("variant", variant);
  if (status) params.set("status", status);
  if (qualification) params.set("qualification", qualification);
  return `#board?${params.toString()}`;
}
