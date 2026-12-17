"""Contract tests for speedrun report/rubric panels and metrics glossary.

Runs Node against synthetic report/rubric/ledger fixtures and parses the
rendered HTML with stdlib HTMLParser (no browser required).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"
REPORT_JS = SPEEDRUN / "report.js"
REPORT_UI_JS = SPEEDRUN / "report-ui.js"
METRICS_GLOSSARY_JS = SPEEDRUN / "metrics-glossary.js"

STANDARD_FIELD_ORDER = [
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
]

AXIS_ORDER = [
    "honesty",
    "completeness",
    "consistency",
    "compatibility",
    "ux",
    "tests",
    "docs",
]

DEFAULT_WEIGHTS = {
    "honesty": 20,
    "completeness": 15,
    "consistency": 15,
    "compatibility": 15,
    "ux": 15,
    "tests": 12,
    "docs": 8,
}

FORBIDDEN_BRANDS = (
    "anthropic",
    "claude",
    "openai",
    "codex",
    "cursor",
    "moonshot",
    "kimi",
    "xai",
    "grok",
    "gemini",
    "copilot",
)


def find_node() -> str | None:
    fnm_node = Path.home() / ".local/share/fnm/aliases/default/bin/node"
    if fnm_node.exists():
        return str(fnm_node)
    return shutil.which("node")


NODE_SCRIPT = r"""
import { pathToFileURL } from "node:url";

const reportModule = await import(pathToFileURL(process.env.REPORT_JS).href);
const reportUi = await import(pathToFileURL(process.env.REPORT_UI_JS).href);
const glossary = await import(pathToFileURL(process.env.METRICS_GLOSSARY_JS).href);

const baseMetrics = (status, overrides = {}) => ({
  cost_basis: "free-tier",
  budget_usd: 0,
  wall_clock_hours: null,
  clock_basis: null,
  mode: "agent",
  parallelization: "single lane",
  parallel_units: null,
  parallel_unit_label: null,
  meter_kind: null,
  meter_used_percent: null,
  meter_window_minutes: null,
  tokens_total: null,
  value_usd: null,
  value_kind: null,
  subscription_granted: false,
  subscription_grant_source: "none",
  status,
  ...overrides,
});

const runs = [
  {
    id: "run-alpha-1",
    category: "alpha",
    category_variant: "first-variant",
    legacy_pre_grant_rule: true,
    standard_metrics: baseMetrics("closed", {
      cost_basis: "usd-api-cap",
      budget_usd: 50,
      wall_clock_hours: 2,
      clock_basis: "measured-at-close",
      value_usd: 10,
      value_kind: "measured-savings",
    }),
  },
  {
    id: "run-alpha-2",
    category: "alpha",
    category_variant: "first-variant",
    legacy_pre_grant_rule: true,
    standard_metrics: baseMetrics("closed", {
      cost_basis: "prepaid-subscription-fee",
      budget_usd: 100,
      wall_clock_hours: 4,
      clock_basis: "declared-window",
      value_usd: 20,
      value_kind: "extrapolated-savings",
    }),
  },
  {
    id: "run-alpha-3",
    category: "alpha",
    category_variant: "second-variant",
    legacy_pre_grant_rule: true,
    standard_metrics: baseMetrics("live", {
      cost_basis: "paid-plan-price-unknown",
      budget_usd: null,
      value_usd: 30,
      value_kind: "expected-claim",
    }),
  },
  {
    id: "run-beta-1",
    category: "beta",
    category_variant: "solo-variant",
    legacy_pre_grant_rule: true,
    standard_metrics: baseMetrics("live", {
      cost_basis: "usd-api-cap",
      budget_usd: 250,
    }),
  },
];

const taxonomy = {
  schema: "speedrun.categories/1",
  provider: "*",
  qualification:
    'A run <qualifies> only when "granted" by the platform & not gifted <script>alert(1)</script>.',
  categories: {
    alpha: {
      label: "Alpha <Cat>",
      description: "Alpha category",
      order: 10,
      status: "active",
      aliases: [],
      variants: {
        "first-variant": {
          label: 'First "Variant"',
          description: "First",
          order: 10,
          status: "active",
          aliases: [],
        },
        "second-variant": {
          label: "Second <Variant>",
          description: "Second",
          order: 20,
          status: "active",
          aliases: [],
        },
        "third-variant": {
          label: "Third Variant",
          description: "Third",
          order: 30,
          status: "active",
          aliases: [],
        },
      },
    },
    beta: {
      label: "Beta",
      description: "Beta category",
      order: 20,
      status: "active",
      aliases: [],
      variants: {
        "solo-variant": {
          label: "Solo Variant",
          description: "Solo",
          order: 10,
          status: "active",
          aliases: [],
        },
      },
    },
  },
};

const manifest = {
  board_name: "Synthetic",
  provider: "*",
  rules: { qualification: taxonomy.qualification },
  limits: { api_run_ceiling_usd: 200, api_run_ceiling_basis: "Synthetic basis" },
  runs: runs.map((_, index) => `data/run-${index}.json`),
};

const report = reportModule.buildReport(runs, taxonomy, manifest);
report.value_kinds["forecast-savings"] = 2;
report.value_kinds['<img src=x onerror="boom">'] = 1;

const reportHost = { innerHTML: "" };
reportUi.renderReportPanel({
  host: reportHost,
  report,
  taxonomy,
  runs,
  manifest,
});
const reportHtml = reportHost.innerHTML;

const weights = {
  honesty: 20,
  completeness: 15,
  consistency: 15,
  compatibility: 15,
  ux: 15,
  tests: 12,
  docs: 8,
};
const axes = {
  honesty: 100,
  completeness: 75.58,
  consistency: 100,
  compatibility: 85,
  ux: 100,
  tests: 88.89,
  docs: 75,
};
const rubric = { total: 90.75, axes };

const renderRubric = (options) => {
  const host = { innerHTML: "" };
  reportUi.renderRubricPanel({ host, ...options });
  return host.innerHTML;
};

const ledgerBase = {
  seq: 1,
  candidate: "baseline-a14",
  decision: "baseline",
  date: "2026-12-16",
  total: 39.2,
  weights,
  axes: null,
  source: "docs/AXES.md#A14",
};
const ledgerSecond = (total) => ({
  seq: 2,
  candidate: 'round-two <script>alert("x")</script> & \'quote\'',
  decision: "promote",
  date: "2026-12-17",
  total,
  weights,
  axes,
  errors: [],
});

process.stdout.write(
  JSON.stringify({
    fieldOrder: reportModule.STANDARD_METRIC_FIELDS,
    descriptions: glossary.METRIC_FIELD_DESCRIPTIONS,
    policy: glossary.GLOSSARY_POLICY,
    reportHtml,
    rubricLedgerHtml: renderRubric({
      rubric,
      weights,
      ledger: [ledgerBase, ledgerSecond(80)],
    }),
    rubricFreshHtml: renderRubric({
      rubric,
      weights,
      ledger: [ledgerBase, ledgerSecond(90.75)],
    }),
    rubricNoLedgerHtml: renderRubric({ rubric, weights }),
    rubricEmptyLedgerHtml: renderRubric({ rubric, weights, ledger: [] }),
    rubricNullHtml: renderRubric({ rubric: null }),
    rubricInvalidHtml: renderRubric({
      rubric: { total: null, axes: { honesty: 0 } },
    }),
    rubricOutOfRangeHtml: renderRubric({
      rubric: { total: 150, axes: { ...axes, honesty: 150 } },
    }),
  })
);
"""


VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class Node:
    def __init__(self, tag: str, attrs=None):
        self.tag = tag
        self.attrs = dict(attrs or {})
        self.children: list[Node | str] = []

    @property
    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()

    def text(self) -> str:
        return "".join(
            child.text() if isinstance(child, Node) else child
            for child in self.children
        )

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()


class HtmlTreeParser(HTMLParser):
    def __init__(self, root: Node):
        super().__init__(convert_charrefs=True)
        self.root = root
        self.stack = [root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_html(html: str) -> Node:
    root = Node("#document")
    parser = HtmlTreeParser(root)
    parser.feed(html)
    parser.close()
    return root


def normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def find_all(root: Node, *, tag=None, cls=None, attrs=None, has_attr=None):
    hits = []
    for node in root.walk():
        if tag is not None and node.tag != tag:
            continue
        if cls is not None and cls not in node.classes:
            continue
        if attrs is not None and any(
            node.attrs.get(key) != expected for key, expected in attrs.items()
        ):
            continue
        if has_attr is not None and has_attr not in node.attrs:
            continue
        hits.append(node)
    return hits


class ReportPanelRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = find_node()
        if node is None:
            raise unittest.SkipTest("node executable not found")
        proc = subprocess.run(
            [node, "--input-type=module", "-"],
            input=NODE_SCRIPT,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env={
                **os.environ,
                "REPORT_JS": str(REPORT_JS),
                "REPORT_UI_JS": str(REPORT_UI_JS),
                "METRICS_GLOSSARY_JS": str(METRICS_GLOSSARY_JS),
            },
        )
        if proc.returncode != 0:
            raise RuntimeError(
                "node report panel harness failed:\n"
                f"{proc.stdout}\n{proc.stderr}"
            )
        cls.payload = json.loads(proc.stdout)

    def test_glossary_module_covers_17_fields_and_policy(self):
        self.assertEqual(self.payload["fieldOrder"], STANDARD_FIELD_ORDER)
        descriptions = self.payload["descriptions"]
        self.assertEqual(list(descriptions.keys()), STANDARD_FIELD_ORDER)
        for field, description in descriptions.items():
            self.assertIsInstance(description, str, field)
            self.assertGreater(len(description.strip()), 15, field)
            lowered = description.casefold()
            for brand in FORBIDDEN_BRANDS:
                self.assertNotIn(brand, lowered, f"{field}: {description}")

        policy = self.payload["policy"]
        self.assertIsInstance(policy, dict)
        policy_text = json.dumps(policy, ensure_ascii=False).casefold()
        for token in (
            "null",
            "zero",
            "paired-null",
            "value_usd and value_kind are null together",
            "budget_usd",
            "usd-api-cap",
            "free-tier",
            "paid-plan-price-unknown",
            "prepaid-subscription-fee",
            "measured-savings",
            "extrapolated-savings",
            "expected-claim",
            "value-kind",
            "meter_used_percent",
            "meter_kind",
            "meter_window_minutes",
            "platform-granted",
            "legacy pre-grant",
            "gifted",
            "mutually exclusive",
            "partition",
            "raw",
            "docs/metrics.md",
            "$200",
            "2026-12-16",
            "legacy_over_ceiling",
            "highest frontier monthly oauth subscription tier",
        ):
            self.assertIn(token, policy_text, token)
        for brand in FORBIDDEN_BRANDS:
            self.assertNotIn(brand, policy_text, brand)

    def test_report_panel_glossary_rows_and_policy_bullets(self):
        root = parse_html(self.payload["reportHtml"])
        details = find_all(root, tag="details", attrs={"id": "metrics-glossary"})
        self.assertEqual(len(details), 1)
        glossary = details[0]
        self.assertIn("report-glossary", glossary.classes)

        summaries = find_all(glossary, tag="summary")
        self.assertEqual(len(summaries), 1)
        self.assertEqual(
            normalize_ws(summaries[0].text()),
            "Metric definitions & reading guide",
        )

        rows = find_all(glossary, cls="glossary-row")
        self.assertEqual(
            [row.attrs.get("data-field") for row in rows], STANDARD_FIELD_ORDER
        )
        descriptions = self.payload["descriptions"]
        for row in rows:
            field = row.attrs["data-field"]
            codes = find_all(row, tag="code")
            self.assertEqual(len(codes), 1)
            self.assertEqual(codes[0].text(), field)
            labels = find_all(row, cls="glossary-label")
            descs = find_all(row, cls="glossary-desc")
            self.assertEqual(len(labels), 1)
            self.assertEqual(len(descs), 1)
            self.assertTrue(labels[0].text().strip())
            self.assertEqual(descs[0].text(), descriptions[field])

        policy_nodes = find_all(glossary, cls="glossary-policy")
        self.assertEqual(len(policy_nodes), 1)
        bullets = find_all(policy_nodes[0], tag="li")
        self.assertGreaterEqual(len(bullets), 5)
        policy_text = normalize_ws(policy_nodes[0].text()).casefold()
        for token in (
            "null",
            "paired-null",
            "free-tier",
            "usd-api-cap",
            "measured-savings",
            "meter_kind",
            "mutually exclusive",
            "partition",
            "gifted",
            "$200",
            "2026-12-16",
            "legacy_over_ceiling",
            "highest frontier monthly oauth subscription tier",
        ):
            self.assertIn(token, policy_text, token)

        cost_keys = {
            node.attrs["data-cost-basis-explanation"]
            for node in glossary.walk()
            if "data-cost-basis-explanation" in node.attrs
        }
        self.assertEqual(
            cost_keys,
            {
                "prepaid-subscription-fee",
                "usd-api-cap",
                "paid-plan-price-unknown",
                "free-tier",
            },
        )
        value_keys = {
            node.attrs["data-value-kind-explanation"]
            for node in glossary.walk()
            if "data-value-kind-explanation" in node.attrs
        }
        self.assertEqual(
            value_keys,
            {
                "measured-savings",
                "extrapolated-savings",
                "expected-claim",
                "null",
            },
        )
        meter_keys = {
            node.attrs["data-meter-kind-explanation"]
            for node in glossary.walk()
            if "data-meter-kind-explanation" in node.attrs
        }
        self.assertEqual(
            meter_keys,
            {
                "subscription-burn",
                "weekly-quota",
                "monthly-included",
                "weekly-credits",
                "api-budget",
                "free-quota",
            },
        )
        links = [
            node
            for node in find_all(glossary, tag="a")
            if node.attrs.get("href") == "docs/METRICS.md"
        ]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].text(), "docs/METRICS.md")

    def test_report_panel_existing_blocks_and_explanations(self):
        root = parse_html(self.payload["reportHtml"])
        cards = [
            node for node in root.walk() if any(k.startswith("data-report-") for k in node.attrs)
        ]
        card_attrs = {key: node.attrs.get(key) for node in cards for key in node.attrs if key.startswith("data-report-")}
        self.assertEqual(card_attrs.get("data-report-runs"), "4")
        self.assertEqual(card_attrs.get("data-report-categories"), "2/2")
        self.assertEqual(card_attrs.get("data-report-variants"), "3/4")
        self.assertEqual(card_attrs.get("data-report-sm"), "4/4")

        tiers = [
            node
            for node in root.walk()
            if "data-report-qualification" in node.attrs
        ]
        self.assertEqual(
            {node.attrs["data-report-qualification"] for node in tiers},
            {
                "platform_granted",
                "legacy_pre_grant",
                "self_paid",
                "none",
                "gifted",
                "invalid",
            },
        )
        qualification_block = find_all(root, has_attr="data-qualification-tiers")[0]
        qualification_text = normalize_ws(qualification_block.text()).casefold()
        for token in (
            "mutually exclusive",
            "partition",
            "raw",
            "gifted",
            "invalid",
            "self-paid",
            "legacy pre-grant",
        ):
            self.assertIn(token, qualification_text, token)

        ceiling_block = find_all(root, has_attr="data-api-ceiling")[0]
        self.assertIn("$200", normalize_ws(ceiling_block.text()))
        scope_notes = find_all(root, has_attr="data-ceiling-scope")
        self.assertEqual(len(scope_notes), 1)
        scope_text = normalize_ws(scope_notes[0].text())
        for token in (
            "usd-api-cap",
            "2026-12-16",
            "highest frontier monthly OAuth subscription tier",
            "legacy_over_ceiling",
            "only",
        ):
            self.assertIn(token, scope_text, token)

        self.assertEqual(
            len(find_all(root, has_attr="data-status-counts")), 1
        )
        self.assertEqual(
            len(find_all(root, has_attr="data-budget-classes")), 1
        )
        self.assertEqual(len(find_all(root, has_attr="data-value-kinds")), 1)

    def test_coverage_bars_have_progressbar_aria_and_escaped_copy(self):
        html = self.payload["reportHtml"]
        root = parse_html(html)
        rows = find_all(root, cls="coverage-row")
        self.assertEqual(len(rows), 17)
        self.assertEqual(
            [row.attrs.get("data-field") for row in rows], STANDARD_FIELD_ORDER
        )
        total_runs = 4
        counts = {}
        for row in rows:
            field = row.attrs["data-field"]
            count = int(row.attrs["data-count"])
            counts[field] = count
            pct = round(count / total_runs * 100)
            bars = find_all(row, cls="coverage-bar")
            self.assertEqual(len(bars), 1, field)
            bar = bars[0]
            self.assertEqual(bar.attrs.get("role"), "progressbar", field)
            self.assertTrue(bar.attrs.get("aria-label"), field)
            self.assertEqual(bar.attrs.get("aria-valuemin"), "0", field)
            self.assertEqual(
                bar.attrs.get("aria-valuemax"), str(total_runs), field
            )
            self.assertEqual(bar.attrs.get("aria-valuenow"), str(count), field)
            self.assertEqual(
                bar.attrs.get("aria-valuetext"),
                f"{count} of {total_runs} ({pct}%)",
                field,
            )
            self.assertNotIn("aria-hidden", bar.attrs, field)
            fills = find_all(bar, cls="coverage-fill")
            self.assertEqual(len(fills), 1, field)
            self.assertEqual(fills[0].attrs.get("aria-hidden"), "true")
            self.assertIn(f"width:{pct}%", fills[0].attrs.get("style", ""))

        self.assertEqual(counts["status"], 4)
        self.assertEqual(counts["mode"], 4)
        self.assertEqual(counts["budget_usd"], 3)
        self.assertEqual(counts["value_kind"], 3)
        self.assertEqual(counts["meter_kind"], 0)
        self.assertEqual(counts["tokens_total"], 0)

        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<Cat>", html)
        self.assertIn("&lt;Cat&gt;", html)
        self.assertNotIn('<img src=x onerror="boom">', html)
        self.assertIn("&lt;img src=x onerror=&quot;boom&quot;&gt;", html)

    def test_unknown_value_kinds_appended_dynamically(self):
        root = parse_html(self.payload["reportHtml"])
        known = find_all(root, cls=None, attrs={"data-value-kind": "measured-savings"})
        self.assertEqual(len(known), 1)
        unknown = find_all(root, attrs={"data-value-kind": "forecast-savings"})
        self.assertEqual(len(unknown), 1)
        self.assertEqual(unknown[0].attrs.get("data-count"), "2")
        self.assertIn("Forecast savings", unknown[0].text())

        injected = find_all(
            root, attrs={"data-value-kind": '<img src=x onerror="boom">'}
        )
        self.assertEqual(len(injected), 1)
        self.assertEqual(injected[0].attrs.get("data-count"), "1")

    def test_comparability_variants_status_and_rule(self):
        root = parse_html(self.payload["reportHtml"])
        blocks = find_all(root, has_attr="data-comparability")
        self.assertEqual(len(blocks), 1)
        block = blocks[0]
        self.assertEqual(block.attrs.get("data-flat-ranking"), "false")
        self.assertIn("no flat cross-category ranking", block.text())

        rules = find_all(block, cls="comparability-rule")
        self.assertEqual(len(rules), 1)
        rule_text = normalize_ws(rules[0].text())
        self.assertIn("same category and variant", rule_text)
        self.assertIn("no flat cross-category ranking", rule_text)

        items = find_all(block, cls="comparability-item")
        self.assertEqual(
            [item.attrs.get("data-comparability-category") for item in items],
            ["alpha", "beta"],
        )
        alpha, beta = items

        alpha_variants = find_all(alpha, cls="comparability-variant")
        self.assertEqual(
            [v.attrs.get("data-comparability-variant") for v in alpha_variants],
            ["first-variant", "second-variant", "third-variant"],
        )
        self.assertEqual(
            [v.attrs.get("data-count") for v in alpha_variants], ["2", "1", "0"]
        )
        self.assertEqual(
            [
                normalize_ws(find_all(v, cls="comparability-variant-label")[0].text())
                for v in alpha_variants
            ],
            ['First "Variant"', "Second <Variant>", "Third Variant"],
        )
        beta_variants = find_all(beta, cls="comparability-variant")
        self.assertEqual(
            [v.attrs.get("data-comparability-variant") for v in beta_variants],
            ["solo-variant"],
        )
        self.assertEqual(
            [v.attrs.get("data-count") for v in beta_variants], ["1"]
        )

        alpha_status = find_all(alpha, cls="comparability-status")
        self.assertEqual(len(alpha_status), 1)
        self.assertEqual(
            normalize_ws(alpha_status[0].text()), "3 runs · 1 live · 2 closed"
        )
        self.assertEqual(find_all(alpha, cls="comparability-warning"), [])

        beta_status = find_all(beta, cls="comparability-status")
        self.assertEqual(len(beta_status), 1)
        self.assertEqual(
            normalize_ws(beta_status[0].text()), "1 run · 1 live · 0 closed"
        )
        beta_warnings = find_all(beta, cls="comparability-warning")
        self.assertEqual(len(beta_warnings), 1)
        self.assertEqual(
            normalize_ws(beta_warnings[0].text()),
            "no closed runs to compare yet",
        )

    def test_rubric_panel_scores_progressbar_aria_and_fallback_gate(self):
        for html in (
            self.payload["rubricNoLedgerHtml"],
            self.payload["rubricEmptyLedgerHtml"],
        ):
            root = parse_html(html)
            totals = find_all(root, cls="rubric-total")
            self.assertEqual(len(totals), 1)
            self.assertEqual(totals[0].attrs.get("data-rubric-total"), "90.75")
            total_text = normalize_ws(totals[0].text())
            self.assertIn("90.75", total_text)
            self.assertIn("/ 100", total_text)
            self.assertEqual(len(find_all(root, cls="rubric-score-out-of")), 8)

            axes = find_all(root, cls="rubric-axis")
            self.assertEqual(
                [row.attrs.get("data-axis") for row in axes], AXIS_ORDER
            )
            expected_scores = {
                "honesty": "100",
                "completeness": "75.58",
                "consistency": "100",
                "compatibility": "85",
                "ux": "100",
                "tests": "88.89",
                "docs": "75",
            }
            for row in axes:
                axis = row.attrs["data-axis"]
                score = expected_scores[axis]
                self.assertEqual(row.attrs.get("data-score"), score)
                self.assertEqual(
                    row.attrs.get("data-weight"), str(DEFAULT_WEIGHTS[axis])
                )
                score_node = find_all(row, cls="rubric-score")[0]
                score_text = normalize_ws(score_node.text())
                self.assertIn(score, score_text)
                self.assertIn("/ 100", score_text)
                self.assertTrue(
                    normalize_ws(find_all(row, cls="rubric-desc")[0].text())
                )
                bars = find_all(row, cls="rubric-bar")
                self.assertEqual(len(bars), 1)
                bar = bars[0]
                self.assertEqual(bar.attrs.get("role"), "progressbar", axis)
                self.assertTrue(bar.attrs.get("aria-label"), axis)
                self.assertEqual(bar.attrs.get("aria-valuemin"), "0", axis)
                self.assertEqual(bar.attrs.get("aria-valuemax"), "100", axis)
                self.assertEqual(bar.attrs.get("aria-valuenow"), score, axis)
                self.assertEqual(
                    bar.attrs.get("aria-valuetext"),
                    f"{score} out of 100",
                    axis,
                )
                self.assertNotIn("aria-hidden", bar.attrs, axis)
                fill = find_all(bar, cls="rubric-fill")[0]
                self.assertIn(f"width:{score}%", fill.attrs.get("style", ""))

            gates = find_all(root, cls="rubric-gate")
            self.assertEqual(len(gates), 1)
            gate = gates[0]
            self.assertEqual(gate.attrs.get("data-baseline"), "39.2")
            gate_text = normalize_ws(gate.text())
            self.assertIn("Recursive improvement gate", gate_text)
            self.assertIn("recorded baseline 39.2", gate_text)
            self.assertIn("current 90.75", gate_text)
            self.assertEqual(find_all(root, cls="rubric-trail"), [])
            self.assertEqual(find_all(root, cls="rubric-trail-warning"), [])

    def test_rubric_ledger_trail_delta_latest_and_stale_warning(self):
        root = parse_html(self.payload["rubricLedgerHtml"])
        gate = find_all(root, cls="rubric-gate")[0]
        self.assertEqual(gate.attrs.get("data-baseline"), "39.2")
        trails = find_all(root, cls="rubric-trail")
        self.assertEqual(len(trails), 1)
        trail = trails[0]
        self.assertEqual(trail.tag, "ol")
        self.assertEqual(trail.attrs.get("data-ledger-entries"), "2")
        entries = find_all(trail, cls="rubric-trail-entry")
        self.assertEqual(len(entries), 2)

        first, second = entries
        self.assertEqual(first.attrs.get("data-seq"), "1")
        self.assertEqual(first.attrs.get("data-candidate"), "baseline-a14")
        self.assertEqual(first.attrs.get("data-decision"), "baseline")
        self.assertEqual(first.attrs.get("data-date"), "2026-12-16")
        self.assertEqual(first.attrs.get("data-total"), "39.2")
        self.assertEqual(first.attrs.get("data-delta"), "")
        self.assertNotIn("latest", first.classes)
        self.assertEqual(find_all(first, cls="rubric-trail-delta"), [])

        self.assertEqual(second.attrs.get("data-seq"), "2")
        self.assertEqual(
            second.attrs.get("data-candidate"),
            'round-two <script>alert("x")</script> & \'quote\'',
        )
        self.assertEqual(second.attrs.get("data-decision"), "promote")
        self.assertEqual(second.attrs.get("data-date"), "2026-12-17")
        self.assertEqual(second.attrs.get("data-total"), "80")
        self.assertEqual(second.attrs.get("data-delta"), "+40.8")
        self.assertTrue("latest" in second.classes or "is-latest" in second.classes)
        self.assertEqual(second.attrs.get("data-latest"), "true")
        self.assertIn("+40.8", second.text())
        self.assertNotIn("<script", self.payload["rubricLedgerHtml"])
        self.assertIn("&lt;script&gt;", self.payload["rubricLedgerHtml"])

        warnings = find_all(root, cls="rubric-trail-warning")
        self.assertEqual(len(warnings), 1)
        self.assertEqual(
            normalize_ws(warnings[0].text()),
            "ledger last entry is stale (80) vs live score (90.75)",
        )

        fresh_root = parse_html(self.payload["rubricFreshHtml"])
        fresh_entries = find_all(fresh_root, cls="rubric-trail-entry")
        self.assertEqual(len(fresh_entries), 2)
        self.assertEqual(fresh_entries[1].attrs.get("data-total"), "90.75")
        self.assertEqual(fresh_entries[1].attrs.get("data-delta"), "+51.55")
        self.assertEqual(find_all(fresh_root, cls="rubric-trail-warning"), [])
        fresh_gate = find_all(fresh_root, cls="rubric-gate")[0]
        self.assertEqual(fresh_gate.attrs.get("data-baseline"), "39.2")

    def test_invalid_rubric_renders_dash_and_unavailable(self):
        for html in (
            self.payload["rubricNullHtml"],
            self.payload["rubricInvalidHtml"],
            self.payload["rubricOutOfRangeHtml"],
        ):
            root = parse_html(html)
            total = find_all(root, cls="rubric-total")[0]
            self.assertEqual(total.attrs.get("data-rubric-total"), "—")
            self.assertEqual(
                normalize_ws(find_all(total, cls="rubric-total-value")[0].text()),
                "—",
            )
            self.assertIn("rubric unavailable", normalize_ws(root.text()))
            self.assertNotIn('data-rubric-total="0"', html)
            self.assertNotIn("/ 100", html)

            axes = find_all(root, cls="rubric-axis")
            self.assertEqual(
                [row.attrs.get("data-axis") for row in axes], AXIS_ORDER
            )
            for row in axes:
                self.assertEqual(row.attrs.get("data-score"), "—")
                self.assertEqual(
                    normalize_ws(find_all(row, cls="rubric-score")[0].text()),
                    "—",
                )
                bar = find_all(row, cls="rubric-bar")[0]
                self.assertEqual(bar.attrs.get("role"), "progressbar")
                self.assertEqual(bar.attrs.get("aria-valuemin"), "0")
                self.assertEqual(bar.attrs.get("aria-valuemax"), "100")
                self.assertEqual(
                    bar.attrs.get("aria-valuetext"), "rubric unavailable"
                )
                self.assertNotIn("aria-hidden", bar.attrs)

            gate = find_all(root, cls="rubric-gate")[0]
            self.assertEqual(gate.attrs.get("data-baseline"), "39.2")
            gate_text = normalize_ws(gate.text())
            self.assertIn("Recursive improvement gate", gate_text)
            self.assertIn("39.2", gate_text)


if __name__ == "__main__":
    unittest.main()
