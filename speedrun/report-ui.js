// DOM rendering helpers for the standard metrics report and quality rubric.
// Builds escaped HTML strings and writes them to the provided host elements.

import {
  STANDARD_METRIC_FIELDS,
  METRIC_FIELD_LABELS,
  AXIS_LABELS,
  AXIS_DESCRIPTIONS,
  DEFAULT_WEIGHTS,
} from "./report.js";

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
    <ul class="report-list">
      ${QUALIFICATION_TIERS.map(([key, label]) =>
        countItem("data-report-qualification", key, label, countOf(qualification[key]))
      ).join("")}
    </ul>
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
    <p class="report-note">A legacy-over-ceiling run is a flagged run over the limit retained as evidence; unflagged over-ceiling runs are surfaced separately.</p>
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
  const valueKindsHtml = `<div class="report-block" data-value-kinds>
    <h3>Value kinds</h3>
    <ul class="report-list">
      ${VALUE_KIND_KEYS.map((key) =>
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
    return `<li class="coverage-row" data-field="${escapeHtml(field)}" data-count="${escapeHtml(count)}">
      <code>${escapeHtml(field)}</code>
      <span class="coverage-label">${escapeHtml(label)}</span>
      <span class="coverage-count">${escapeHtml(count)}/${escapeHtml(totalRuns)}</span>
      <div class="coverage-bar" aria-hidden="true"><div class="coverage-fill" style="width:${escapeHtml(pct)}%"></div></div>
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
    <ul class="comparability-list">
      ${comparabilityEntries
        .map(([slug, item]) => {
          const label = item.label || taxonomy?.categories?.[slug]?.label || titleizeSlug(slug) || slug;
          const count = countOf(item.count);
          const variantsWithRuns = countOf(item.variants_with_runs);
          const note = item.note || "";
          return `<li class="comparability-item" data-comparability-category="${escapeHtml(slug)}">
            <div class="comparability-head">
              <strong>${escapeHtml(label)}</strong>
              <span class="comparability-meta">${escapeHtml(count)} run(s) · ${escapeHtml(variantsWithRuns)} variant(s) with runs</span>
            </div>
            ${note ? `<p class="comparability-note">${escapeHtml(note)}</p>` : ""}
          </li>`;
        })
        .join("")}
    </ul>
  </div>`;

  host.innerHTML = `${datasetHtml}
    <div class="report-columns">${qualificationHtml}${apiCeilingHtml}</div>
    <div class="report-columns">${statusHtml}${budgetHtml}${valueKindsHtml}</div>
    ${coverageHtml}
    ${comparabilityHtml}`;
}

export function renderRubricPanel({ host, rubric, weights } = {}) {
  if (!host) return;
  const safeRubric = rubric && typeof rubric === "object" ? rubric : {};
  const axes = safeRubric.axes && typeof safeRubric.axes === "object" ? safeRubric.axes : {};
  const weightSource =
    weights && typeof weights === "object" ? weights : DEFAULT_WEIGHTS || {};
  const totalStr = trimNumber(safeRubric.total);
  const rows = RUBRIC_AXES.map((axis) => {
    const rawScore = Number(axes[axis]);
    const safeScore = Number.isFinite(rawScore) ? rawScore : 0;
    const scoreStr = trimNumber(safeScore);
    const fillPct = trimNumber(Math.max(0, Math.min(100, safeScore)));
    const rawWeight = Object.prototype.hasOwnProperty.call(weightSource, axis)
      ? weightSource[axis]
      : DEFAULT_WEIGHTS?.[axis] ?? 0;
    const weightStr = trimNumber(rawWeight);
    const label = AXIS_LABELS?.[axis] || titleizeSlug(axis);
    const description = AXIS_DESCRIPTIONS?.[axis] || "";
    return `<li class="rubric-axis" data-axis="${escapeHtml(axis)}" data-score="${escapeHtml(scoreStr)}" data-weight="${escapeHtml(weightStr)}">
      <div class="rubric-axis-head">
        <strong class="rubric-label">${escapeHtml(label)}</strong>
        <span class="rubric-weight">weight ${escapeHtml(weightStr)}%</span>
        <span class="rubric-score">${escapeHtml(scoreStr)}</span>
      </div>
      <div class="rubric-bar" aria-hidden="true"><div class="rubric-fill" style="width:${escapeHtml(fillPct)}%"></div></div>
      <p class="rubric-desc">${escapeHtml(description)}</p>
    </li>`;
  }).join("");

  host.innerHTML = `<div class="rubric-total" data-rubric-total="${escapeHtml(totalStr)}">
      <span class="rubric-total-label">Weighted quality score</span>
      <span class="rubric-total-value">${escapeHtml(totalStr)}</span>
      <span class="rubric-total-max">/ 100</span>
    </div>
    <ol class="rubric-axes">${rows}</ol>
    <p class="rubric-gate" data-baseline="${RECORDED_BASELINE}"><strong>Recursive improvement gate:</strong> a candidate is promoted only on strict improvement over the recorded baseline with no blocking errors; recorded baseline ${RECORDED_BASELINE} → current ${escapeHtml(totalStr)}.</p>`;
}
