"""Contract tests for rubric/validator hardening (canonical qualification rule + gate axes)."""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"
DATA = SPEEDRUN / "data"
SCRIPT = SPEEDRUN / "scripts" / "validate_board.py"
SPEC = importlib.util.spec_from_file_location("validate_board_rubric", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(VALIDATOR)

TAXONOMY_PATH = DATA / "categories.json"
MANIFEST_PATH = DATA / "manifest.json"
REPORT_JS = SPEEDRUN / "report.js"

CANONICAL_RULE = (
    "A run qualifies only when its subscription was granted by the platform "
    "itself — not gifted, borrowed, shared, or token-abused."
)
REVERSED_RULE = (
    "A run qualifies only when its subscription was not gifted, borrowed, "
    "shared, or token-abused — granted by the platform itself."
)
WEAK_RULE = "Runs qualify when fair."
TRUNCATED_RULE = (
    "A run qualifies only when its subscription was granted by the platform "
    "itself — not gifted."
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_dataset_path(base: Path, rel: str) -> Path:
    for candidate in (base / rel, base.parent / rel, ROOT / rel):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(rel)


def find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    fnm = (
        Path.home()
        / ".local"
        / "share"
        / "fnm"
        / "aliases"
        / "default"
        / "bin"
        / "node"
    )
    if fnm.is_file():
        return str(fnm)
    return None


REPORT_HARNESS = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import { pathToFileURL } from "node:url";

const reportModule = await import(pathToFileURL(process.env.REPORT_JS).href);

const AXIS_NAMES = [
  "honesty",
  "completeness",
  "consistency",
  "compatibility",
  "ux",
  "tests",
  "docs",
];
const CANONICAL =
  "A run qualifies only when its subscription was granted by the platform itself — not gifted, borrowed, shared, or token-abused.";
const REVERSED =
  "A run qualifies only when its subscription was not gifted, borrowed, shared, or token-abused — granted by the platform itself.";
const WEAK = "Runs qualify when fair.";
const TRUNCATED =
  "A run qualifies only when its subscription was granted by the platform itself — not gifted.";

const clone = (value) => JSON.parse(JSON.stringify(value));
const loadJson = (path) => JSON.parse(fs.readFileSync(path, "utf8"));

function assertScoreShape(score, context) {
  assert.deepEqual(
    Object.keys(score).sort(),
    ["axes", "total"],
    `${context} scoreDataset shape`
  );
  assert.deepEqual(
    Object.keys(score.axes).sort(),
    [...AXIS_NAMES].sort(),
    `${context} axes keys`
  );
  for (const axis of AXIS_NAMES) {
    assert.equal(typeof score.axes[axis], "number", `${context} ${axis} type`);
    assert.ok(Number.isFinite(score.axes[axis]), `${context} ${axis} finite`);
  }
  assert.equal(typeof score.total, "number", `${context} total type`);
  assert.ok(Number.isFinite(score.total), `${context} total finite`);
}

assert.equal(
  reportModule.CANONICAL_QUALIFICATION_RULE,
  CANONICAL,
  "report.js canonical rule must match the frozen contract"
);
assert.equal(
  typeof reportModule.qualificationMentionsRule,
  "function",
  "report.js must export qualificationMentionsRule"
);
assert.equal(reportModule.qualificationMentionsRule(CANONICAL), true);
const spacedRule = "  " + CANONICAL.replaceAll(" ", "\n  ") + "  ";
assert.equal(
  reportModule.qualificationMentionsRule(spacedRule),
  true,
  "normalized whitespace must be accepted"
);
for (const [label, value] of [
  ["reversed", REVERSED],
  ["weak", WEAK],
  ["truncated", TRUNCATED],
  ["empty", ""],
  ["null", null],
]) {
  assert.equal(
    reportModule.qualificationMentionsRule(value),
    false,
    `${label} qualification phrasing must be rejected`
  );
}

// --- actual ds4cc dataset baseline ----------------------------------------
const manifest = loadJson(process.env.MANIFEST_PATH);
const taxonomy = loadJson(process.env.TAXONOMY_PATH);
const runPaths = JSON.parse(process.env.RUN_PATHS);
const runs = runPaths.map(loadJson);
const baseline = reportModule.scoreDataset(runs, taxonomy, manifest);
assertScoreShape(baseline, "ds4cc baseline");
assert.deepEqual(baseline, {
  axes: {
    compatibility: 85,
    completeness: 75.58,
    consistency: 100,
    docs: 75,
    honesty: 100,
    tests: 88.89,
    ux: 100,
  },
  total: 90.75,
});
assert.equal(Object.keys(baseline).length, 2);
assert.equal(Object.keys(baseline.axes).length, 7);

// --- synthetic clean fixture ----------------------------------------------
const cleanTaxonomy = {
  schema: "speedrun.categories/1",
  provider: "*",
  qualification: CANONICAL,
  categories: {
    seed: {
      label: "Seed",
      description: "Foundational single-budget burn.",
      order: 10,
      status: "active",
      aliases: [],
      variants: {
        "subscription-burn": {
          label: "Subscription burn",
          description: "Subscription burn variant.",
          order: 10,
          status: "active",
          aliases: [],
        },
      },
    },
  },
};
const cleanRun = {
  id: "clean-run",
  provider: "*",
  category: "seed",
  category_variant: "subscription-burn",
  status: "closed",
  budget_usd: 100,
  standard_metrics: {
    cost_basis: "prepaid-subscription-fee",
    budget_usd: 100,
    wall_clock_hours: 10,
    clock_basis: "measured-at-close",
    mode: "agent",
    parallelization: "4 L1 seats",
    parallel_units: 4,
    parallel_unit_label: "l1-seats",
    meter_kind: "monthly-included",
    meter_used_percent: 100,
    meter_window_minutes: 10080,
    tokens_total: 100000,
    value_usd: 500,
    value_kind: "measured-savings",
    subscription_granted: true,
    subscription_grant_source: "platform",
    status: "closed",
  },
};
const cleanManifest = {
  schema: "speedrun.fixtures/1",
  provider: "*",
  qualification: CANONICAL,
  rules: { qualification: CANONICAL },
  limits: {
    api_run_ceiling_usd: 200,
    api_run_ceiling_basis: "Synthetic ceiling basis",
  },
  runs: ["runs/clean-run.json"],
  featured_run_id: "clean-run",
  live_strip_run_id: "clean-run",
};
const cleanRuns = [cleanRun];
const cleanScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  cleanManifest
);
assertScoreShape(cleanScore, "clean synthetic");
for (const axis of AXIS_NAMES) {
  assert.equal(cleanScore.axes[axis], 100, `clean ${axis}`);
}
assert.equal(cleanScore.total, 100, "clean synthetic total");

const spacedTaxonomy = clone(cleanTaxonomy);
spacedTaxonomy.qualification = spacedRule;
const spacedManifest = clone(cleanManifest);
spacedManifest.qualification = " " + CANONICAL.replaceAll(" ", "\t") + " ";
spacedManifest.rules.qualification = CANONICAL.replaceAll(" ", "  ") + " ";
assert.deepEqual(
  reportModule.scoreDataset(cleanRuns, spacedTaxonomy, spacedManifest),
  cleanScore,
  "whitespace-normalized canonical rule must still reach 100"
);

for (const [label, rule] of [
  ["weak", WEAK],
  ["reversed", REVERSED],
  ["truncated", TRUNCATED],
]) {
  const badTaxonomy = clone(cleanTaxonomy);
  badTaxonomy.qualification = rule;
  const badManifest = clone(cleanManifest);
  badManifest.qualification = rule;
  badManifest.rules.qualification = rule;
  const badScore = reportModule.scoreDataset(
    cleanRuns,
    badTaxonomy,
    badManifest
  );
  assertScoreShape(badScore, `${label} taxonomy`);
  assert.ok(
    badScore.axes.tests < 100,
    `${label} taxonomy must penalize tests`
  );
  assert.ok(
    badScore.axes.docs < 100,
    `${label} taxonomy must penalize docs`
  );
  assert.ok(badScore.total < 100, `${label} taxonomy must lower total`);
}

// completeness manifest-qualification point: present+equal earns it,
// present-but-wrong and absent both earn 0.
const absentQualManifest = clone(cleanManifest);
delete absentQualManifest.qualification;
const wrongQualManifest = clone(cleanManifest);
wrongQualManifest.qualification = WEAK;
const reversedQualManifest = clone(cleanManifest);
reversedQualManifest.qualification = REVERSED;
const absentQualScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  absentQualManifest
);
const wrongQualScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  wrongQualManifest
);
const reversedQualScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  reversedQualManifest
);
assert.ok(
  wrongQualScore.axes.completeness < cleanScore.axes.completeness,
  "present-but-wrong manifest qualification must lose completeness point"
);
assert.equal(
  wrongQualScore.axes.completeness,
  absentQualScore.axes.completeness,
  "absent manifest qualification must stay at 0 like wrong"
);
assert.equal(
  reversedQualScore.axes.completeness,
  absentQualScore.axes.completeness,
  "reversed manifest qualification earns no completeness point"
);
assert.ok(wrongQualScore.axes.tests < cleanScore.axes.tests);
assert.ok(wrongQualScore.axes.docs < cleanScore.axes.docs);
assert.ok(reversedQualScore.axes.docs < cleanScore.axes.docs);

const weakRulesManifest = clone(cleanManifest);
weakRulesManifest.rules.qualification = REVERSED;
const weakRulesScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  weakRulesManifest
);
assert.ok(
  weakRulesScore.axes.docs < cleanScore.axes.docs,
  "reversed rules qualification must penalize docs"
);

const wrongProviderManifest = clone(cleanManifest);
wrongProviderManifest.provider = "xai";
const wrongProviderScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  wrongProviderManifest
);
assert.ok(
  wrongProviderScore.axes.completeness < cleanScore.axes.completeness,
  "wrong manifest.provider must penalize completeness"
);

// --- gateCandidate axis non-regression ------------------------------------
const gate = reportModule.gateCandidate;
const base = { total: 50, axes: { honesty: 80, docs: 70 } };
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 } }),
  true,
  "equal axes are allowed"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 85, docs: 75 } }),
  true,
  "improved axes are allowed"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 79, docs: 70 } }),
  false,
  "axis regression must block"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80 } }),
  false,
  "missing candidate axis must block"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70, ux: 1 } }),
  true,
  "extra candidate axis is allowed"
);
for (const [label, value] of [
  ["string", "80"],
  ["null", null],
  ["NaN", NaN],
  ["Infinity", Infinity],
]) {
  assert.equal(
    gate(base, { total: 60, axes: { honesty: value, docs: 70 } }),
    false,
    `non-numeric/non-finite candidate axis (${label}) must block`
  );
}
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80 - 5e-10, docs: 70 } }),
  true,
  "within 1e-9 epsilon is allowed"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80 - 1e-6, docs: 70 } }),
  false,
  "beyond 1e-9 epsilon must block"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: 0 }),
  true
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: [] }),
  true
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: false }),
  true
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: 1 }),
  false
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: ["x"] }),
  false
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: true }),
  false
);
assert.equal(
  gate({ total: 50, axes: {} }, { total: 60 }),
  true,
  "empty before axes keeps old behavior"
);
assert.equal(
  gate({ total: 50 }, { total: 60, axes: { honesty: 0 } }),
  true,
  "absent before axes keeps old behavior"
);
assert.equal(
  gate({ total: 50, axes: { honesty: 80 } }, { total: 60 }),
  true,
  "absent after axes keeps old behavior"
);
assert.equal(
  gate({ total: 50, axes: [80] }, { total: 60, axes: { honesty: 0 } }),
  true,
  "non-plain before axes keeps old behavior"
);
assert.equal(
  gate(base, { total: 50, axes: { honesty: 80, docs: 70 } }),
  false,
  "total regression still blocks"
);
assert.equal(
  gate(base, { total: 60, axes: { honesty: 80, docs: 70 }, errors: 1 }),
  false,
  "blocking errors still block with non-regressing axes"
);
"""


class ValidatorHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json(MANIFEST_PATH)
        cls.taxonomy = load_json(TAXONOMY_PATH)

    def test_canonical_rule_matches_dataset_and_constant(self):
        self.assertEqual(
            VALIDATOR._normalize_ws(self.taxonomy["qualification"]),
            CANONICAL_RULE,
        )
        self.assertEqual(
            VALIDATOR.CANONICAL_QUALIFICATION_RULE,
            CANONICAL_RULE,
        )

    def test_taxonomy_qualification_requires_canonical_rule(self):
        for label, rule in (
            ("weak", WEAK_RULE),
            ("reversed", REVERSED_RULE),
            ("truncated", TRUNCATED_RULE),
            ("empty", ""),
            ("whitespace", "   "),
        ):
            taxonomy = copy.deepcopy(self.taxonomy)
            taxonomy["qualification"] = rule
            errors = VALIDATOR.validate_taxonomy(taxonomy)
            self.assertTrue(
                errors, f"{label} taxonomy qualification must be rejected"
            )
            self.assertTrue(
                any("qualification" in error for error in errors),
                f"{label} error should mention qualification: {errors}",
            )
        spaced = copy.deepcopy(self.taxonomy)
        spaced["qualification"] = (
            "  " + CANONICAL_RULE.replace(" ", "\n  ") + "  "
        )
        self.assertEqual(VALIDATOR.validate_taxonomy(spaced), [])

    def test_manifest_rules_qualification_requires_canonical_rule(self):
        for label, rule in (
            ("weak", WEAK_RULE),
            ("reversed", REVERSED_RULE),
            ("truncated", TRUNCATED_RULE),
            ("empty", ""),
        ):
            manifest = copy.deepcopy(self.manifest)
            manifest["rules"]["qualification"] = rule
            errors, _ = VALIDATOR.validate_manifest(
                manifest, DATA, TAXONOMY_PATH
            )
            self.assertTrue(
                errors, f"{label} manifest rules qualification must be rejected"
            )
            self.assertTrue(
                any("rules.qualification" in error for error in errors),
                f"{label} error should mention rules.qualification: {errors}",
            )
        spaced = copy.deepcopy(self.manifest)
        spaced["rules"]["qualification"] = (
            "  " + CANONICAL_RULE.replace(" ", "\n  ") + "  "
        )
        errors, _ = VALIDATOR.validate_manifest(spaced, DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])

    def test_manifest_top_level_qualification_when_present(self):
        self.assertNotIn("qualification", self.manifest)
        errors, _ = VALIDATOR.validate_manifest(
            self.manifest, DATA, TAXONOMY_PATH
        )
        self.assertEqual(errors, [])

        for label, rule in (
            ("weak", WEAK_RULE),
            ("reversed", REVERSED_RULE),
            ("truncated", TRUNCATED_RULE),
            ("empty", ""),
        ):
            manifest = copy.deepcopy(self.manifest)
            manifest["qualification"] = rule
            errors, _ = VALIDATOR.validate_manifest(
                manifest, DATA, TAXONOMY_PATH
            )
            self.assertTrue(
                errors,
                f"{label} manifest.qualification must be rejected",
            )
            self.assertTrue(
                any("qualification" in error for error in errors),
                f"{label} error should mention qualification: {errors}",
            )

        good = copy.deepcopy(self.manifest)
        good["qualification"] = CANONICAL_RULE
        errors, _ = VALIDATOR.validate_manifest(good, DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])

        spaced = copy.deepcopy(self.manifest)
        spaced["qualification"] = (
            "  " + CANONICAL_RULE.replace(" ", "\n  ") + "  "
        )
        errors, _ = VALIDATOR.validate_manifest(spaced, DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])

    def test_manifest_provider_when_present(self):
        self.assertNotIn("provider", self.manifest)
        errors, _ = VALIDATOR.validate_manifest(
            self.manifest, DATA, TAXONOMY_PATH
        )
        self.assertEqual(errors, [])

        good = copy.deepcopy(self.manifest)
        good["provider"] = "*"
        errors, _ = VALIDATOR.validate_manifest(good, DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])

        for bad in ("xai", "", 123):
            manifest = copy.deepcopy(self.manifest)
            manifest["provider"] = bad
            errors, _ = VALIDATOR.validate_manifest(
                manifest, DATA, TAXONOMY_PATH
            )
            self.assertTrue(
                any("provider" in error for error in errors),
                f"provider {bad!r} must be rejected: {errors}",
            )

    def test_dataset_baseline_still_valid(self):
        errors, summary = VALIDATOR.validate_dataset(DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])
        self.assertEqual(summary["runs"], 9)
        self.assertEqual(summary["errors"], 0)


class ReportRubricHardeningTests(unittest.TestCase):
    def test_report_scoring_and_gate_harness(self):
        node = find_node()
        self.assertIsNotNone(node, "node executable not found")
        manifest = load_json(MANIFEST_PATH)
        run_paths = [
            str(resolve_dataset_path(DATA, rel)) for rel in manifest["runs"]
        ]
        proc = subprocess.run(
            [node, "--input-type=module", "-e", REPORT_HARNESS],
            capture_output=True,
            text=True,
            check=False,
            env={
                **os.environ,
                "REPORT_JS": str(REPORT_JS),
                "MANIFEST_PATH": str(MANIFEST_PATH),
                "TAXONOMY_PATH": str(TAXONOMY_PATH),
                "RUN_PATHS": json.dumps(run_paths),
            },
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"rubric hardening harness failed:\n{proc.stdout}\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
