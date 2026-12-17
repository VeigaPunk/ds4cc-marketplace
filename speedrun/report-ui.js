// DOM rendering helpers for the standard metrics report and quality rubric.
// Builds escaped HTML strings and writes them to the provided host elements.

import {
  STANDARD_METRIC_FIELDS,
  METRIC_FIELD_LABELS,
  AXIS_LABELS,
  AXIS_DESCRIPTIONS,
  DEFAULT_WEIGHTS,
} from "./report.js";
import {
  METRIC_FIELD_DESCRIPTIONS,
  GLOSSARY_POLICY,
} from "./metrics-glossary.js";

const QUALIFICATION_TIERS = [
  ["platform_granted", "platform-granted"],
  ["legacy_pre_grant", "legacy pre-grant"],
  ["self_paid", "self-paid"],
  ["none", "none"],
  ["gifted", "gifted"],
  ["invalid", "invalid"],
];

const STATUS_KEYS = ["closed", "live", "announced"];
const STATUS_LABELS = {
  closed: "Closed",
  live: "Live",
  announced: "Announced",
  missing: "Missing",
};

const BUDGET_CLASS_LABELS = {
  null: "Null",
  zero: "Zero",
  positive: "Positive",
  negative: "Negative",
};

const COST_BASIS_KEYS = [
  "prepaid-subscription-fee",
  "usd-api-cap",
  "paid-plan-price-unknown",
  "free-tier",
];

const COST_BASIS_LABELS = {
  "prepaid-subscription-fee": "Prepaid subscription fee",
  "usd-api-cap": "USD API cap",
  "paid-plan-price-unknown": "Paid plan price unknown",
  "free-tier": "Free tier",
};

const VALUE_KIND_KEYS = [
  "measured-savings",
  "extrapolated-savings",
  "expected-claim",
  "null",
];

const VALUE_KIND_LABELS = {
  "measured-savings": "Measured savings",
  "extrapolated-savings": "Extrapolated savings",
  "expected-claim": "Expected claim",
  null: "Null / missing",
};

const RUBRIC_AXES = [
  "honesty",
  "completeness",
  "consistency",
  "compatibility",
  "ux",
  "tests",
  "docs",
];

const RECORDED_BASELINE = "39.2";

const COST_BASIS_DESCRIPTIONS = {
  "prepaid-subscription-fee": "Prepaid subscription price paid upfront; budget_usd > 0.",
  "usd-api-cap": "Hard USD API budget cap; budget_usd > 0; the only cost basis subject to the ceiling.",
  "paid-plan-price-unknown": "Paid plan whose price is not disclosed; budget_usd is null.",
  "free-tier": "Free tier with no paid budget; budget_usd is 0.",
};

const VALUE_KIND_DESCRIPTIONS = {
  "measured-savings": "Measured or realized savings; preferred for the headline value_usd.",
  "extrapolated-savings": "Projected or extrapolated savings, not realized.",
  "expected-claim": "Expected or claim-ready estimate, not received value.",
  null: "Missing or unspecified value_kind, including runs without standard_metrics.",
};

const METER_KIND_DESCRIPTIONS = {
  "subscription-burn": "Consuming a prepaid subscription allowance to exhaustion.",
  "weekly-quota": "Share of a recurring weekly quota.",
  "monthly-included": "Share of a monthly included allowance.",
  "weekly-credits": "Share of a recurring weekly credit balance.",
  "api-budget": "Share of a capped USD API budget.",
  "free-quota": "Unmetered or free-tier quota with no paid spend.",
};

const POLICY_KEYS = [
  "nullZeroPolicy",
  "pairedNullRules",
  "budgetCostBasisRules",
  "valueKindSemantics",
  "meterSemantics",
  "qualificationTierPartition",
  "ceilingScope",
];

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function countOf(value) {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isFiniteScore(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function isScoreInRange(value) {
  return isFiniteScore(value) && value >= 0 && value <= 100;
}

function effectiveRunStatus(run) {
  if (!run || typeof run !== "object") return "";
  const sm = isPlainObject(run.standard_metrics) ? run.standard_metrics : null;
  const status = sm ? sm.status : run.status;
  return typeof status === "string" ? status : "";
}

function categoryStatusComposition(runList, slug) {
  const composition = { total: 0, closed: 0, live: 0, announced: 0 };
  if (!Array.isArray(runList)) return composition;
  for (const run of runList) {
    if (!run || typeof run !== "object") continue;
    const rawCategory = run.category;
    const category = rawCategory == null ? "uncategorized" : rawCategory;
    if (String(category) !== String(slug)) continue;
    composition.total += 1;
    const status = effectiveRunStatus(run);
    if (status === "closed" || status === "live" || status === "announced") {
      composition[status] += 1;
    }
  }
  return composition;
}

function sortedVariantEntries(slug, item, taxonomy) {
  const raw = isPlainObject(item?.variants) ? item.variants : {};
  const keys = Object.keys(raw);
  const taxVariants =
    taxonomy && isPlainObject(taxonomy.categories)
      ? taxonomy.categories[slug]?.variants
      : null;
  if (!isPlainObject(taxVariants)) return keys.map((key) => [key, raw[key]]);
  const positions = new Map(Object.keys(taxVariants).map((key, i) => [key, i]));
  const entries = keys.map((key, index) => {
    const rawOrder = Number(taxVariants[key]?.order);
    return {
      key,
      index,
      order: Number.isFinite(rawOrder) ? rawOrder : Number.POSITIVE_INFINITY,
      taxIndex: positions.has(key) ? positions.get(key) : Number.POSITIVE_INFINITY,
    };
  });
  entries.sort((a, b) => {
    if (a.order !== b.order) return a.order < b.order ? -1 : 1;
    if (a.taxIndex !== b.taxIndex) return a.taxIndex < b.taxIndex ? -1 : 1;
    return a.index - b.index;
  });
  return entries.map(({ key }) => [key, raw[key]]);
}

function trimNumber(value, decimals = 2) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "0";
  return String(Number(n.toFixed(decimals)));
}

function titleizeSlug(slug) {
  const words = String(slug || "").split("-").filter(Boolean);
  if (!words.length) return "";
  return [words[0].charAt(0).toUpperCase() + words[0].slice(1), ...words.slice(1)].join(" ");
}

function countItem(attrName, key, label, count) {
  const safeKey = escapeHtml(key);
  const safeCount = escapeHtml(count);
  return `<li ${attrName}="${safeKey}" data-count="${safeCount}"><span>${escapeHtml(label)}</span> <strong>${safeCount}</strong></li>`;
}

function sortedComparabilityEntries(categories, taxonomy) {
  const map = categories && typeof categories === "object" ? categories : {};
  const slugs = Object.keys(map);
  const taxCats =
    taxonomy && taxonomy.categories && typeof taxonomy.categories === "object"
      ? taxonomy.categories
      : null;
  if (!taxCats) return slugs.map((slug) => [slug, map[slug] || {}]);
  const taxPositions = new Map(Object.keys(taxCats).map((slug, i) => [slug, i]));
  const entries = slugs.map((slug, index) => {
    const rawOrder = Number(taxCats[slug]?.order);
    return {
      slug,
      index,
      order: Number.isFinite(rawOrder) ? rawOrder : Number.POSITIVE_INFINITY,
      taxIndex: taxPositions.has(slug) ? taxPositions.get(slug) : Number.POSITIVE_INFINITY,
    };
  });
  entries.sort((a, b) => {
    if (a.order !== b.order) return a.order < b.order ? -1 : 1;
    if (a.taxIndex !== b.taxIndex) return a.taxIndex < b.taxIndex ? -1 : 1;
    return a.index - b.index;
  });
  return entries.map(({ slug }) => [slug, map[slug] || {}]);
}

function glossaryPolicyEntries() {
  const entries = [];
  if (!isPlainObject(GLOSSARY_POLICY)) return entries;
  for (const key of POLICY_KEYS) {
    const text = GLOSSARY_POLICY[key];
    if (typeof text === "string" && text.trim()) entries.push([key, text]);
  }
  for (const [key, value] of Object.entries(GLOSSARY_POLICY)) {
    if (POLICY_KEYS.includes(key) || key === "docsLink") continue;
    if (typeof value === "string" && value.trim()) entries.push([key, value]);
  }
  return entries;
}

function renderMetricsGlossaryHtml() {
  const policyHtml = glossaryPolicyEntries()
    .map(([key, text]) => `<li data-glossary-policy="${escapeHtml(key)}">${escapeHtml(text)}</li>`)
    .join("");
  const rowsHtml = STANDARD_METRIC_FIELDS.map((field) => {
    const label = METRIC_FIELD_LABELS?.[field] || field;
    const description = METRIC_FIELD_DESCRIPTIONS?.[field] || "";
    return `<li class="glossary-row" data-field="${escapeHtml(field)}">
        <code>${escapeHtml(field)}</code>
        <span class="glossary-label">${escapeHtml(label)}</span>
        <span class="glossary-desc">${escapeHtml(description)}</span>
      </li>`;
  }).join("");
  const costBasisHtml = COST_BASIS_KEYS.map(
    (key) =>
      `<li data-cost-basis-explanation="${escapeHtml(key)}"><code>${escapeHtml(key)}</code> — ${escapeHtml(COST_BASIS_DESCRIPTIONS[key] || "")}</li>`
  ).join("");
  const valueKindHtml = VALUE_KIND_KEYS.map(
    (key) =>
      `<li data-value-kind-explanation="${escapeHtml(key)}"><code>${escapeHtml(key)}</code> — ${escapeHtml(VALUE_KIND_DESCRIPTIONS[key] || "")}</li>`
  ).join("");
  const meterKindHtml = Object.keys(METER_KIND_DESCRIPTIONS)
    .map(
      (key) =>
        `<li data-meter-kind-explanation="${escapeHtml(key)}"><code>${escapeHtml(key)}</code> — ${escapeHtml(METER_KIND_DESCRIPTIONS[key])}</li>`
    )
    .join("");
  const docsHref =
    typeof GLOSSARY_POLICY?.docsLink === "string" && GLOSSARY_POLICY.docsLink
      ? GLOSSARY_POLICY.docsLink
      : "docs/METRICS.md";
  return `<details id="metrics-glossary" class="report-glossary">
    <summary>Metric definitions &amp; reading guide</summary>
    <div class="glossary-body">
      <section class="glossary-section" data-glossary-section="policy">
        <h3>Reading guide</h3>
        <ul class="glossary-policy">${policyHtml}</ul>
      </section>
      <section class="glossary-section" data-glossary-section="fields">
        <h3>Standard metric fields</h3>
        <ul class="glossary-list">${rowsHtml}</ul>
      </section>
      <section class="glossary-section" data-glossary-section="budget">
        <h3>Budget cost-basis keys</h3>
        <ul class="glossary-keys">${costBasisHtml}</ul>
      </section>
      <section class="glossary-section" data-glossary-section="value">
        <h3>Value-kind keys</h3>
        <ul class="glossary-keys">${valueKindHtml}</ul>
      </section>
      <section class="glossary-section" data-glossary-section="meter">
        <h3>Meter-kind keys</h3>
        <ul class="glossary-keys">${meterKindHtml}</ul>
      </section>
      <p class="report-note glossary-docs">Full metrics and validation contract: <a href="${escapeHtml(docsHref)}">${escapeHtml(docsHref)}</a></p>
    </div>
  </details>`;
}

export function renderReportPanel({ host, report, taxonomy, runs, manifest } = {}) {
  if (!host) return;
  const safeReport = report && typeof report === "object" ? report : {};
  const dataset = safeReport.dataset && typeof safeReport.dataset === "object" ? safeReport.dataset : {};
  const coverage = dataset.coverage && typeof dataset.coverage === "object" ? dataset.coverage : {};
  const totalRuns = countOf(
    dataset.runs ?? (Array.isArray(runs) ? runs.length : 0)
  );
  const categoriesCovered = countOf(coverage.categories_covered ?? dataset.categories);
  const categoriesTotal = countOf(coverage.categories_total ?? dataset.categories);
  const variantsCovered = countOf(coverage.variants_covered ?? dataset.variants_covered ?? dataset.variants);
  const variantsTotal = countOf(coverage.variants_total ?? dataset.variants);
  const runsWithSm = countOf(coverage.runs_with_standard_metrics);

  const datasetHtml = `<div class="report-dataset">
    <div class="report-card" data-report-runs="${escapeHtml(totalRuns)}">
      <span class="report-card-value">${escapeHtml(totalRuns)}</span>
      <span class="report-card-label">runs on the board</span>
    </div>
    <div class="report-card" data-report-categories="${escapeHtml(`${categoriesCovered}/${categoriesTotal}`)}">
      <span class="report-card-value">${escapeHtml(`${categoriesCovered}/${categoriesTotal}`)}</span>
      <span class="report-card-label">categories covered</span>
    </div>
    <div class="report-card" data-report-variants="${escapeHtml(`${variantsCovered}/${variantsTotal}`)}">
      <span class="report-card-value">${escapeHtml(`${variantsCovered}/${variantsTotal}`)}</span>
      <span class="report-card-label">variants covered</span>
    </div>
    <div class="report-card" data-report-sm="${escapeHtml(`${runsWithSm}/${totalRuns}`)}">
      <span class="report-card-value">${escapeHtml(`${runsWithSm}/${totalRuns}`)}</span>
      <span class="report-card-label">with standard metrics</span>
    </div>
  </div>`;

  const qualification = safeReport.qualification && typeof safeReport.qualification === "object" ? safeReport.qualification : {};
  const qualificationRule = taxonomy?.qualification || manifest?.rules?.qualification || "";
  const qualificationHtml = `<div class="report-block" data-qualification-tiers>
    <h3>Qualification</h3>
    ${qualificationRule ? `<p class="report-rule"><strong>Rule:</strong> ${escapeHtml(qualificationRule)}</p>` : ""}
    <p class="report-note" data-qualification-partition>Tiers platform-granted, legacy pre-grant, and invalid are mutually exclusive and partition all runs; self-paid, none, and gifted are raw grant-source tallies that overlap the tiers. Gifted is always rejected; invalid covers runs that are neither a valid platform grant nor valid legacy pre-grant (including missing standard_metrics).</p>
    <ul class="report-list">
      ${QUALIFICATION_TIERS.map(([key, label]) =>
        countItem("data-report-qualification", key, label, countOf(qualification[key]))
      ).join("")}
    </ul>
    <p class="report-note" data-qualification-raw>legacy pre-grant = self-paid + none; the raw self-paid, none, and gifted tallies count subscription_grant_source values directly.</p>
  </div>`;

  const apiCeiling = safeReport.api_ceiling && typeof safeReport.api_ceiling === "object" ? safeReport.api_ceiling : {};
  const ceilingRaw = apiCeiling.ceiling_usd;
  const ceilingNum = ceilingRaw == null || ceilingRaw === "" ? NaN : Number(ceilingRaw);
  const ceilingText = Number.isFinite(ceilingNum) ? `$${trimNumber(ceilingNum)}` : "—";
  const apiCeilingHtml = `<div class="report-block" data-api-ceiling>
    <h3>API run ceiling</h3>
    <p class="report-ceiling"><span class="report-ceiling-value">${escapeHtml(ceilingText)}</span> <span class="report-ceiling-label">ceiling</span></p>
    <ul class="report-list">
      ${countItem("data-api-ceiling-count", "within", "within ceiling", countOf(apiCeiling.within))}
      ${countItem("data-api-ceiling-count", "legacy_over", "legacy over ceiling", countOf(apiCeiling.legacy_over))}
      ${countItem("data-api-ceiling-count", "over_unflagged", "over ceiling, unflagged", countOf(apiCeiling.over_unflagged))}
    </ul>
    <p class="report-note" data-ceiling-scope>Applies only to runs with cost_basis <code>usd-api-cap</code>, anchored to the highest frontier monthly OAuth subscription tier as of 2026-12-16. A legacy-over-ceiling run is a flagged run over the limit retained as evidence via <code>legacy_over_ceiling: true</code> (the legacy flag exception); unflagged over-ceiling runs are surfaced separately.</p>
  </div>`;

  const statusCounts = safeReport.status_counts && typeof safeReport.status_counts === "object" ? safeReport.status_counts : {};
  const statusKeys = [...STATUS_KEYS];
  if (Object.prototype.hasOwnProperty.call(statusCounts, "missing")) statusKeys.push("missing");
  for (const key of Object.keys(statusCounts)) {
    if (!statusKeys.includes(key)) statusKeys.push(key);
  }
  const statusHtml = `<div class="report-block" data-status-counts>
    <h3>Status</h3>
    <ul class="report-list">
      ${statusKeys
        .map((key) =>
          countItem("data-status-count", key, STATUS_LABELS[key] || titleizeSlug(key), countOf(statusCounts[key]))
        )
        .join("")}
    </ul>
  </div>`;

  const budget = safeReport.budget_classes && typeof safeReport.budget_classes === "object" ? safeReport.budget_classes : {};
  const budgetClassKeys = ["null", "zero", "positive"];
  if (Object.prototype.hasOwnProperty.call(budget, "negative") || countOf(budget.negative) > 0) {
    budgetClassKeys.push("negative");
  }
  const costBasis = budget.cost_basis && typeof budget.cost_basis === "object" ? budget.cost_basis : {};
  const costBasisKeys = [...COST_BASIS_KEYS];
  for (const key of Object.keys(costBasis)) {
    if (!costBasisKeys.includes(key)) costBasisKeys.push(key);
  }
  const budgetHtml = `<div class="report-block" data-budget-classes>
    <h3>Budget classes</h3>
    <ul class="report-list">
      ${budgetClassKeys
        .map((key) => countItem("data-budget-class", key, BUDGET_CLASS_LABELS[key] || titleizeSlug(key), countOf(budget[key])))
        .join("")}
    </ul>
    <p class="report-subhead">Cost basis</p>
    <ul class="report-list">
      ${costBasisKeys
        .map((key) =>
          countItem("data-cost-basis", key, COST_BASIS_LABELS[key] || titleizeSlug(key), countOf(costBasis[key]))
        )
        .join("")}
    </ul>
  </div>`;

  const valueKinds = safeReport.value_kinds && typeof safeReport.value_kinds === "object" ? safeReport.value_kinds : {};
  const valueKindKeys = [...VALUE_KIND_KEYS];
  for (const key of Object.keys(valueKinds)) {
    if (!valueKindKeys.includes(key)) valueKindKeys.push(key);
  }
  const valueKindsHtml = `<div class="report-block" data-value-kinds>
    <h3>Value kinds</h3>
    <ul class="report-list">
      ${valueKindKeys.map((key) =>
        countItem("data-value-kind", key, VALUE_KIND_LABELS[key] || titleizeSlug(key), countOf(valueKinds[key]))
      ).join("")}
    </ul>
  </div>`;

  const nullCoverage =
    safeReport.standard_metrics_null_coverage &&
    typeof safeReport.standard_metrics_null_coverage === "object"
      ? safeReport.standard_metrics_null_coverage
      : {};
  const coverageRows = STANDARD_METRIC_FIELDS.map((field) => {
    const count = countOf(nullCoverage[field]);
    const pct = totalRuns > 0 ? Math.round((count / totalRuns) * 100) : 0;
    const label = METRIC_FIELD_LABELS?.[field] || field;
    const valueText = `${count} of ${totalRuns} (${pct}%)`;
    return `<li class="coverage-row" data-field="${escapeHtml(field)}" data-count="${escapeHtml(count)}">
      <code>${escapeHtml(field)}</code>
      <span class="coverage-label">${escapeHtml(label)}</span>
      <span class="coverage-count">${escapeHtml(count)}/${escapeHtml(totalRuns)}</span>
      <div class="coverage-bar" role="progressbar" aria-label="${escapeHtml(`${label} (${field}) coverage`)}" aria-valuemin="0" aria-valuemax="${escapeHtml(totalRuns)}" aria-valuenow="${escapeHtml(count)}" aria-valuetext="${escapeHtml(valueText)}"><div class="coverage-fill" aria-hidden="true" style="width:${escapeHtml(pct)}%"></div></div>
    </li>`;
  }).join("");
  const coverageHtml = `<div class="report-block" data-metric-coverage>
    <h3>Standard metrics coverage</h3>
    <p class="report-note">Non-null values per standard metric field across ${escapeHtml(totalRuns)} run(s).</p>
    <ul class="coverage-list">${coverageRows}</ul>
  </div>`;

  const comparability =
    safeReport.comparability && typeof safeReport.comparability === "object" ? safeReport.comparability : {};
  const flatRanking = comparability.flat_cross_category_ranking === true ? "true" : "false";
  const comparabilityNote =
    comparability.note ||
    "Comparisons are only valid within a category (and preferably the same variant); no flat cross-category ranking is emitted.";
  const comparabilityEntries = sortedComparabilityEntries(comparability.categories, taxonomy);
  const comparabilityHtml = `<div class="report-block" data-comparability data-flat-ranking="${escapeHtml(flatRanking)}">
    <h3>Comparability</h3>
    <p class="report-note">${escapeHtml(comparabilityNote)}</p>
    <p class="comparability-rule report-note">Compare only within the same category and variant; variants are not interchangeable, and no flat cross-category ranking is emitted.</p>
    <ul class="comparability-list">
      ${comparabilityEntries
        .map(([slug, item]) => {
          const label = item.label || taxonomy?.categories?.[slug]?.label || titleizeSlug(slug) || slug;
          const count = countOf(item.count);
          const variantsWithRuns = countOf(item.variants_with_runs);
          const note = item.note || "";
          const composition = categoryStatusComposition(runs, slug);
          const runWord = composition.total === 1 ? "run" : "runs";
          let statusText = `${composition.total} ${runWord} · ${composition.live} live · ${composition.closed} closed`;
          if (composition.announced > 0) statusText += ` · ${composition.announced} announced`;
          const variantItems = sortedVariantEntries(slug, item, taxonomy)
            .map(([variantSlug, variantCount]) => {
              const variantLabel =
                taxonomy?.categories?.[slug]?.variants?.[variantSlug]?.label ||
                titleizeSlug(variantSlug) ||
                variantSlug;
              const safeCount = countOf(variantCount);
              return `<li class="comparability-variant" data-comparability-variant="${escapeHtml(variantSlug)}" data-count="${escapeHtml(safeCount)}"><span class="comparability-variant-label">${escapeHtml(variantLabel)}</span> <strong>${escapeHtml(safeCount)}</strong></li>`;
            })
            .join("");
          return `<li class="comparability-item" data-comparability-category="${escapeHtml(slug)}">
            <div class="comparability-head">
              <strong>${escapeHtml(label)}</strong>
              <span class="comparability-meta">${escapeHtml(count)} run(s) · ${escapeHtml(variantsWithRuns)} variant(s) with runs</span>
            </div>
            ${note ? `<p class="comparability-note">${escapeHtml(note)}</p>` : ""}
            <p class="comparability-status">${escapeHtml(statusText)}</p>
            ${composition.closed === 0 ? `<p class="comparability-warning">no closed runs to compare yet</p>` : ""}
            <ul class="comparability-variants">${variantItems}</ul>
          </li>`;
        })
        .join("")}
    </ul>
  </div>`;

  const glossaryHtml = renderMetricsGlossaryHtml();
  host.innerHTML = `${datasetHtml}
    <div class="report-columns">${qualificationHtml}${apiCeilingHtml}</div>
    <div class="report-columns">${statusHtml}${budgetHtml}${valueKindsHtml}</div>
    ${coverageHtml}
    ${comparabilityHtml}
    ${glossaryHtml}`;
}

export function renderRubricPanel({ host, rubric, weights, ledger } = {}) {
  if (!host) return;
  const safeRubric = isPlainObject(rubric) ? rubric : {};
  const axes = isPlainObject(safeRubric.axes) ? safeRubric.axes : {};
  const rubricAvailable =
    isScoreInRange(safeRubric.total) &&
    RUBRIC_AXES.every((axis) => isScoreInRange(axes[axis]));
  const totalStr = rubricAvailable ? trimNumber(safeRubric.total) : "—";
  const weightSource = isPlainObject(weights) ? weights : DEFAULT_WEIGHTS || {};
  const rows = RUBRIC_AXES.map((axis) => {
    const rawWeight = Object.prototype.hasOwnProperty.call(weightSource, axis)
      ? weightSource[axis]
      : DEFAULT_WEIGHTS?.[axis] ?? 0;
    const weightStr = trimNumber(rawWeight);
    const label = AXIS_LABELS?.[axis] || titleizeSlug(axis);
    const description = AXIS_DESCRIPTIONS?.[axis] || "";
    const scoreValid = rubricAvailable && isScoreInRange(axes[axis]);
    const safeScore = scoreValid ? axes[axis] : 0;
    const scoreStr = scoreValid ? trimNumber(safeScore) : "—";
    const fillPct = scoreValid ? trimNumber(Math.max(0, Math.min(100, safeScore))) : "0";
    const ariaValueNow = scoreValid ? scoreStr : "0";
    const ariaValueText = scoreValid ? `${scoreStr} out of 100` : "rubric unavailable";
    return `<li class="rubric-axis" data-axis="${escapeHtml(axis)}" data-score="${escapeHtml(scoreStr)}" data-weight="${escapeHtml(weightStr)}">
      <div class="rubric-axis-head">
        <strong class="rubric-label">${escapeHtml(label)}</strong>
        <span class="rubric-weight">weight ${escapeHtml(weightStr)}%</span>
        <span class="rubric-score">${escapeHtml(scoreStr)}${scoreValid ? ` <span class="rubric-score-out-of">/ 100</span>` : ""}</span>
      </div>
      <div class="rubric-bar" role="progressbar" aria-label="${escapeHtml(`${label} score out of 100`)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${escapeHtml(ariaValueNow)}" aria-valuetext="${escapeHtml(ariaValueText)}"><div class="rubric-fill" aria-hidden="true" style="width:${escapeHtml(fillPct)}%"></div></div>
      <p class="rubric-desc">${escapeHtml(description)}</p>
    </li>`;
  }).join("");

  const ledgerEntries = Array.isArray(ledger) ? ledger.filter(isPlainObject) : [];
  const hasLedger = ledgerEntries.length > 0;
  const firstTotal = hasLedger ? ledgerEntries[0].total : undefined;
  const baselineStr = hasLedger
    ? isFiniteScore(firstTotal)
      ? trimNumber(firstTotal)
      : "—"
    : RECORDED_BASELINE;

  let trailHtml = "";
  let staleWarningHtml = "";
  if (hasLedger) {
    let previousTotal = null;
    const entryHtml = ledgerEntries
      .map((entry, index) => {
        const seq = entry.seq == null || entry.seq === "" ? index + 1 : entry.seq;
        const candidate = entry.candidate == null ? "" : String(entry.candidate);
        const decision = entry.decision == null ? "" : String(entry.decision);
        const date = entry.date == null ? "" : String(entry.date);
        const totalValid = isFiniteScore(entry.total);
        const entryTotalStr = totalValid ? trimNumber(entry.total) : "—";
        let deltaAttr = "";
        let deltaHtml = "";
        if (index > 0 && totalValid && isFiniteScore(previousTotal)) {
          const delta = Number((entry.total - previousTotal).toFixed(2));
          const deltaStr = delta > 0 ? `+${trimNumber(delta)}` : trimNumber(delta);
          deltaAttr = deltaStr;
          deltaHtml = ` <span class="rubric-trail-delta">${escapeHtml(deltaStr)}</span>`;
        }
        if (totalValid) previousTotal = entry.total;
        const isLatest = index === ledgerEntries.length - 1;
        const classes = `rubric-trail-entry${isLatest ? " latest is-latest" : ""}`;
        return `<li class="${classes}" data-seq="${escapeHtml(seq)}" data-candidate="${escapeHtml(candidate)}" data-decision="${escapeHtml(decision)}" data-date="${escapeHtml(date)}" data-total="${escapeHtml(entryTotalStr)}" data-delta="${escapeHtml(deltaAttr)}"${isLatest ? ' data-latest="true" aria-current="true"' : ""}>
            <span class="rubric-trail-seq">#${escapeHtml(seq)}</span>
            <span class="rubric-trail-candidate">${escapeHtml(candidate)}</span>
            <span class="rubric-trail-decision">${escapeHtml(decision)}</span>
            <span class="rubric-trail-date">${escapeHtml(date)}</span>
            <span class="rubric-trail-total">${escapeHtml(entryTotalStr)}</span>${deltaHtml}
          </li>`;
      })
      .join("");
    trailHtml = `<ol class="rubric-trail" data-ledger-entries="${escapeHtml(ledgerEntries.length)}" data-baseline="${escapeHtml(baselineStr)}">${entryHtml}</ol>`;
    const lastTotal = ledgerEntries[ledgerEntries.length - 1].total;
    if (isFiniteScore(lastTotal) && rubricAvailable && Math.abs(lastTotal - safeRubric.total) > 1e-9) {
      staleWarningHtml = `<p class="rubric-trail-warning" role="status">ledger last entry is stale (${escapeHtml(trimNumber(lastTotal))}) vs live score (${escapeHtml(trimNumber(safeRubric.total))})</p>`;
    }
  }

  const totalMaxHtml = rubricAvailable
    ? `<span class="rubric-total-max rubric-score-out-of">/ 100</span>`
    : "";
  const unavailableHtml = rubricAvailable
    ? ""
    : `<p class="rubric-unavailable" role="status">rubric unavailable</p>`;
  const gateHtml = `<p class="rubric-gate" data-baseline="${escapeHtml(baselineStr)}"><strong>Recursive improvement gate:</strong> a candidate is promoted only on strict improvement over the recorded baseline with no blocking errors; recorded baseline ${escapeHtml(baselineStr)} → current ${escapeHtml(totalStr)}.</p>`;

  host.innerHTML = `<div class="rubric-total" data-rubric-total="${escapeHtml(totalStr)}">
      <span class="rubric-total-label">Weighted quality score</span>
      <span class="rubric-total-value">${escapeHtml(totalStr)}</span>
      ${totalMaxHtml}
    </div>
    ${unavailableHtml}
    <ol class="rubric-axes">${rows}</ol>
    ${gateHtml}
    ${trailHtml}
    ${staleWarningHtml}`;
}
