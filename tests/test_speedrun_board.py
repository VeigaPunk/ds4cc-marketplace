"""Contract tests for the Token Speedrun board: standard metrics, taxonomy, UI/JS."""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"
DATA = SPEEDRUN / "data"
SCRIPT = SPEEDRUN / "scripts" / "validate_board.py"
SPEC = importlib.util.spec_from_file_location("validate_board", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(VALIDATOR)

TAXONOMY_PATH = DATA / "categories.json"
MANIFEST_PATH = DATA / "manifest.json"
BOARD_JS = SPEEDRUN / "board.js"
MAIN_JS = SPEEDRUN / "main.js"
INDEX_HTML = SPEEDRUN / "index.html"
README = SPEEDRUN / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
PAGES_WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"
VALIDATE_WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"

STANDARD_FIELDS = {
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
}
COST_BASIS = {
    "prepaid-subscription-fee",
    "usd-api-cap",
    "paid-plan-price-unknown",
    "free-tier",
}
CLOCK_BASIS = {
    "declared-window",
    "goal-clock",
    "session-elapsed",
    "measured-at-close",
    "self-reported-estimate",
}
MODES = {"agent", "debate", "company"}
PARALLEL_LABELS = {"concurrent-agents", "peers", "l1-seats", "satellites"}
METER_KINDS = {
    "subscription-burn",
    "weekly-quota",
    "monthly-included",
    "weekly-credits",
    "api-budget",
    "free-quota",
}
VALUE_KINDS = {"measured-savings", "extrapolated-savings", "expected-claim"}
GRANT_SOURCES = {"platform", "gifted", "none"}
STATUSES = {"closed", "live", "announced"}
TAXONOMY_STATUSES = {"active", "proposed", "deprecated"}
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]*$")
PROVIDER_STOPWORDS = {
    "api",
    "cloud",
    "model",
    "studio",
    "token",
    "plan",
    "bot",
    "free",
    "tier",
    "oauth",
    "systems",
    "labs",
}

EXPECTED_RUN_VARIANTS = {
    "veigapunk-kimi-200-usd-48h": ("seed", "subscription-burn"),
    "veigapunk-codex-ultra-oauth-20x-2026-08-24": ("oneshot", "burst-swarm"),
    "veigapunk-cursor-ultra-ufo-core-2026-08-25": ("oneshot", "goal-swarm"),
    "veigapunk-supergrok-oauth-groknight-2026-09-13": ("fleet", "quota-fleet"),
    "veigapunk-swe2-groknight": ("fleet", "quota-fleet"),
    "veigapunk-xai-api-groknight-300usd": ("fleet", "budget-fleet"),
    "veigapunk-tp-infnet-crossbreed-avalanche-2026-08-27": (
        "avalanche",
        "staggered-waves",
    ),
    "veigapunk-grokbot-qa-debate-2026-09-15": ("debate", "round-table"),
    "poteto-grokbot-company-2026-09-15": ("company", "staffed-company"),
}
EXPECTED_CATEGORIES = {"seed", "oneshot", "fleet", "avalanche", "debate", "company"}
EXPECTED_VARIANTS = {
    "subscription-burn",
    "burst-swarm",
    "goal-swarm",
    "quota-fleet",
    "budget-fleet",
    "staggered-waves",
    "round-table",
    "staffed-company",
}


def resolve_dataset_path(base: Path, rel: str) -> Path:
    for candidate in (base / rel, base.parent / rel, ROOT / rel):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(rel)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    fnm = Path.home() / ".local" / "share" / "fnm" / "aliases" / "default" / "bin" / "node"
    if fnm.is_file():
        return str(fnm)
    return None


class CorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json(MANIFEST_PATH)
        cls.taxonomy = load_json(TAXONOMY_PATH)
        cls.runs = []
        for rel in cls.manifest["runs"]:
            cls.runs.append(load_json(resolve_dataset_path(DATA, rel)))
        cls.runs_by_id = {run["id"]: run for run in cls.runs}
        cls.limits = cls.manifest.get("limits", {})

    def test_manifest_taxonomy_rules_and_limits(self):
        self.assertEqual(self.manifest.get("taxonomy"), "data/categories.json")
        rules = self.manifest.get("rules")
        self.assertIsInstance(rules, dict)
        qualification = rules.get("qualification")
        self.assertIsInstance(qualification, str)
        self.assertTrue(qualification.strip())
        self.assertIn("platform", qualification.lower())
        self.assertIn("gift", qualification.lower())
        limits = self.manifest.get("limits")
        self.assertIsInstance(limits, dict)
        self.assertEqual(limits.get("api_run_ceiling_usd"), 200)
        basis = limits.get("api_run_ceiling_basis")
        self.assertIsInstance(basis, str)
        self.assertTrue(basis.strip())
        self.assertIn("200", basis)
        self.assertEqual(len(self.manifest["runs"]), 9)
        self.assertEqual(len(self.runs), 9)
        self.assertEqual(len(self.runs_by_id), 9)

    def test_corpus_counts(self):
        self.assertEqual(len(self.runs), 9)
        self.assertEqual(len(self.taxonomy["categories"]), 6)
        variants = sum(
            len(meta["variants"]) for meta in self.taxonomy["categories"].values()
        )
        self.assertEqual(variants, 8)
        statuses = Counter(run["status"] for run in self.runs)
        self.assertEqual(statuses, Counter({"closed": 7, "live": 1, "announced": 1}))
        for run in self.runs:
            self.assertEqual(run["standard_metrics"]["status"], run["status"], run["id"])
        budgets = Counter()
        for run in self.runs:
            budget = run["budget_usd"]
            self.assertEqual(run["standard_metrics"]["budget_usd"], budget, run["id"])
            if budget is None:
                budgets["null"] += 1
            elif budget == 0:
                budgets["zero"] += 1
            else:
                budgets["positive"] += 1
        self.assertEqual(budgets, Counter({"null": 4, "zero": 2, "positive": 3}))

    def test_taxonomy_schema_and_slugs(self):
        self.assertEqual(self.taxonomy.get("schema"), "speedrun.categories/1")
        self.assertEqual(self.taxonomy.get("provider"), "*")
        self.assertTrue(str(self.taxonomy.get("qualification", "")).strip())
        self.assertEqual(set(self.taxonomy["categories"]), EXPECTED_CATEGORIES)
        seen_variants = set()
        names: set[str] = set()
        for cat, meta in self.taxonomy["categories"].items():
            self.assertRegex(cat, SLUG_RE)
            self.assertNotIn(cat, names)
            names.add(cat)
            for field in ("label", "description"):
                self.assertIsInstance(meta.get(field), str)
                self.assertTrue(meta[field].strip())
            self.assertIsInstance(meta.get("order"), int)
            self.assertNotIsInstance(meta.get("order"), bool)
            self.assertIn(meta.get("status"), TAXONOMY_STATUSES)
            self.assertIsInstance(meta.get("aliases"), list)
            for alias in meta["aliases"]:
                self.assertRegex(alias, SLUG_RE)
                self.assertNotIn(alias, names)
                names.add(alias)
            self.assertIsInstance(meta.get("variants"), dict)
            self.assertTrue(meta["variants"])
            for variant, vmeta in meta["variants"].items():
                self.assertRegex(variant, SLUG_RE)
                self.assertNotIn(variant, names)
                names.add(variant)
                seen_variants.add(variant)
                for field in ("label", "description"):
                    self.assertIsInstance(vmeta.get(field), str)
                    self.assertTrue(vmeta[field].strip())
                self.assertIsInstance(vmeta.get("order"), int)
                self.assertNotIsInstance(vmeta.get("order"), bool)
                self.assertIn(vmeta.get("status"), TAXONOMY_STATUSES)
                self.assertIsInstance(vmeta.get("aliases"), list)
                for alias in vmeta["aliases"]:
                    self.assertRegex(alias, SLUG_RE)
                    self.assertNotIn(alias, names)
                    names.add(alias)
        self.assertEqual(seen_variants, EXPECTED_VARIANTS)
        self.assertEqual(VALIDATOR.validate_taxonomy(self.taxonomy), [])

    def test_variant_mapping_and_coverage(self):
        mapping = {}
        counts = Counter()
        for run in self.runs:
            key = (run.get("category"), run.get("category_variant"))
            mapping[run["id"]] = key
            counts[key] += 1
            cat_meta = self.taxonomy["categories"].get(key[0])
            self.assertIsNotNone(cat_meta, run["id"])
            vmeta = cat_meta["variants"].get(key[1])
            self.assertIsNotNone(vmeta, run["id"])
            self.assertEqual(vmeta["status"], "active", run["id"])
        self.assertEqual(mapping, EXPECTED_RUN_VARIANTS)
        self.assertEqual(sum(counts.values()), 9)
        self.assertEqual(counts[("fleet", "quota-fleet")], 2)
        for cat, meta in self.taxonomy["categories"].items():
            for variant, vmeta in meta["variants"].items():
                count = counts[(cat, variant)]
                if vmeta["status"] == "active":
                    self.assertGreaterEqual(count, 1, f"{cat}/{variant}")
                elif vmeta["status"] == "proposed":
                    self.assertEqual(count, 0, f"{cat}/{variant}")

    def test_validator_accepts_dataset_and_cli(self):
        errors, summary = VALIDATOR.validate_dataset(DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])
        self.assertEqual(summary["runs"], 9)
        self.assertEqual(summary["categories"], 6)
        self.assertEqual(summary["variants"], 8)
        self.assertEqual(summary["errors"], 0)
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--base",
                str(DATA),
                "--taxonomy",
                str(TAXONOMY_PATH),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["errors"], [])
        self.assertEqual(payload["summary"]["runs"], 9)

    def test_all_runs_standard_metrics_contract(self):
        for run in self.runs:
            run_id = run["id"]
            with self.subTest(run=run_id):
                self.assertEqual(
                    VALIDATOR.validate_run(run, self.taxonomy, self.limits), []
                )
                sm = run["standard_metrics"]
                self.assertEqual(set(sm), STANDARD_FIELDS)
                self.assertIn(sm["cost_basis"], COST_BASIS)
                self.assertTrue(
                    sm["budget_usd"] is None
                    or (is_number(sm["budget_usd"]) and sm["budget_usd"] >= 0)
                )
                self.assertTrue(
                    sm["wall_clock_hours"] is None
                    or (is_number(sm["wall_clock_hours"]) and sm["wall_clock_hours"] >= 0)
                )
                self.assertTrue(
                    sm["clock_basis"] is None or sm["clock_basis"] in CLOCK_BASIS
                )
                self.assertIn(sm["mode"], MODES)
                self.assertIsInstance(sm["parallelization"], str)
                self.assertTrue(sm["parallelization"].strip())
                self.assertTrue(
                    sm["parallel_units"] is None
                    or (is_number(sm["parallel_units"]) and sm["parallel_units"] > 0)
                )
                self.assertTrue(
                    sm["parallel_unit_label"] is None
                    or sm["parallel_unit_label"] in PARALLEL_LABELS
                )
                self.assertTrue(
                    sm["meter_kind"] is None or sm["meter_kind"] in METER_KINDS
                )
                self.assertTrue(
                    sm["meter_used_percent"] is None
                    or (
                        is_number(sm["meter_used_percent"])
                        and 0 <= sm["meter_used_percent"] <= 100
                    )
                )
                self.assertTrue(
                    sm["meter_window_minutes"] is None
                    or (
                        is_number(sm["meter_window_minutes"])
                        and sm["meter_window_minutes"] > 0
                    )
                )
                self.assertTrue(
                    sm["tokens_total"] is None
                    or (is_number(sm["tokens_total"]) and sm["tokens_total"] >= 0)
                )
                self.assertTrue(
                    sm["value_usd"] is None
                    or (is_number(sm["value_usd"]) and sm["value_usd"] >= 0)
                )
                self.assertTrue(
                    sm["value_kind"] is None or sm["value_kind"] in VALUE_KINDS
                )
                self.assertIs(sm["subscription_granted"], True)
                self.assertEqual(sm["subscription_grant_source"], "platform")
                self.assertIn(sm["status"], STATUSES)
                self.assertEqual(sm["status"], run["status"])
                self.assertEqual(sm["budget_usd"], run["budget_usd"])

                self.assertEqual(
                    sm["wall_clock_hours"] is None, sm["clock_basis"] is None
                )
                self.assertEqual(
                    sm["parallel_units"] is None,
                    sm["parallel_unit_label"] is None,
                )
                self.assertEqual(sm["value_usd"] is None, sm["value_kind"] is None)
                if sm["meter_used_percent"] is not None:
                    self.assertIsNotNone(sm["meter_kind"])
                if sm["cost_basis"] == "free-tier":
                    self.assertEqual(sm["budget_usd"], 0)
                if sm["cost_basis"] == "paid-plan-price-unknown":
                    self.assertIsNone(sm["budget_usd"])
                if sm["status"] in {"live", "announced"}:
                    self.assertIsNone(sm["wall_clock_hours"])
                if sm["cost_basis"] == "usd-api-cap":
                    if sm["budget_usd"] is not None and sm["budget_usd"] > 200:
                        self.assertIs(run.get("legacy_over_ceiling"), True)
                    else:
                        self.assertFalse(run.get("legacy_over_ceiling") is True)
                else:
                    self.assertFalse(run.get("legacy_over_ceiling") is True)

    def test_evidence_spot_checks(self):
        codex = self.runs_by_id["veigapunk-codex-ultra-oauth-20x-2026-08-24"]
        codex_sm = codex["standard_metrics"]
        self.assertEqual(codex_sm["wall_clock_hours"], 1.02)
        self.assertEqual(codex_sm["clock_basis"], "goal-clock")
        self.assertEqual(codex_sm["meter_used_percent"], 60)
        self.assertEqual(codex_sm["meter_window_minutes"], 10080)
        self.assertEqual(codex_sm["tokens_total"], 46397151)

        cursor = self.runs_by_id["veigapunk-cursor-ultra-ufo-core-2026-08-25"]
        cursor_sm = cursor["standard_metrics"]
        self.assertEqual(cursor_sm["wall_clock_hours"], 26.09)
        self.assertEqual(cursor_sm["clock_basis"], "measured-at-close")
        self.assertEqual(cursor_sm["meter_used_percent"], 79.001)
        self.assertEqual(cursor_sm["tokens_total"], 5600000000)
        self.assertEqual(cursor_sm["value_usd"], 1515)
        self.assertEqual(cursor_sm["value_kind"], "measured-savings")
        self.assertEqual(cursor_sm["parallel_units"], 28)
        self.assertEqual(cursor_sm["parallel_unit_label"], "peers")

        supergrok = self.runs_by_id["veigapunk-supergrok-oauth-groknight-2026-09-13"]
        supergrok_sm = supergrok["standard_metrics"]
        self.assertEqual(supergrok_sm["wall_clock_hours"], 4.39)
        self.assertEqual(supergrok_sm["meter_used_percent"], 100)
        self.assertEqual(supergrok_sm["meter_window_minutes"], 10080)
        self.assertEqual(supergrok_sm["value_usd"], 5000)
        self.assertEqual(supergrok_sm["value_kind"], "expected-claim")
        self.assertEqual(supergrok_sm["parallel_units"], 8)
        self.assertEqual(supergrok_sm["parallel_unit_label"], "l1-seats")

        swe2 = self.runs_by_id["veigapunk-swe2-groknight"]
        swe2_sm = swe2["standard_metrics"]
        self.assertEqual(swe2_sm["wall_clock_hours"], 10.94)
        self.assertEqual(swe2_sm["meter_used_percent"], 45)
        self.assertEqual(swe2_sm["value_usd"], 16183)
        self.assertEqual(swe2_sm["value_kind"], "expected-claim")
        self.assertEqual(swe2_sm["parallel_units"], 8)
        self.assertEqual(swe2_sm["parallel_unit_label"], "l1-seats")

        xai = self.runs_by_id["veigapunk-xai-api-groknight-300usd"]
        xai_sm = xai["standard_metrics"]
        self.assertEqual(xai["budget_usd"], 300)
        self.assertEqual(xai_sm["budget_usd"], 300)
        self.assertEqual(xai_sm["cost_basis"], "usd-api-cap")
        self.assertEqual(xai_sm["wall_clock_hours"], 0.25)
        self.assertEqual(xai_sm["meter_used_percent"], 0)
        self.assertIs(xai.get("legacy_over_ceiling"), True)
        self.assertEqual(
            sum(1 for run in self.runs if run.get("legacy_over_ceiling") is True), 1
        )

        tp = self.runs_by_id["veigapunk-tp-infnet-crossbreed-avalanche-2026-08-27"]
        tp_sm = tp["standard_metrics"]
        self.assertEqual(tp_sm["wall_clock_hours"], 2)
        self.assertEqual(tp_sm["clock_basis"], "declared-window")
        self.assertEqual(tp_sm["meter_used_percent"], 31.4)
        self.assertEqual(tp_sm["parallel_units"], 16)
        self.assertEqual(tp_sm["parallel_unit_label"], "l1-seats")

        debate = self.runs_by_id["veigapunk-grokbot-qa-debate-2026-09-15"]
        debate_sm = debate["standard_metrics"]
        self.assertEqual(debate_sm["budget_usd"], 0)
        self.assertEqual(debate_sm["cost_basis"], "free-tier")
        self.assertIsNone(debate_sm["wall_clock_hours"])
        self.assertIsNone(debate_sm["clock_basis"])
        self.assertEqual(debate_sm["mode"], "debate")
        self.assertEqual(debate_sm["parallel_units"], 6)
        self.assertEqual(debate_sm["parallel_unit_label"], "satellites")
        self.assertEqual(debate["status"], "announced")

        company = self.runs_by_id["poteto-grokbot-company-2026-09-15"]
        company_sm = company["standard_metrics"]
        self.assertEqual(company_sm["budget_usd"], 0)
        self.assertEqual(company_sm["cost_basis"], "free-tier")
        self.assertIsNone(company_sm["wall_clock_hours"])
        self.assertIsNone(company_sm["clock_basis"])
        self.assertEqual(company_sm["mode"], "company")
        self.assertIsNone(company_sm["parallel_units"])
        self.assertIsNone(company_sm["parallel_unit_label"])
        self.assertEqual(company["status"], "live")

        seed = self.runs_by_id["veigapunk-kimi-200-usd-48h"]
        seed_sm = seed["standard_metrics"]
        self.assertEqual(seed["budget_usd"], 200)
        self.assertEqual(seed_sm["budget_usd"], 200)
        self.assertEqual(seed_sm["cost_basis"], "prepaid-subscription-fee")
        self.assertEqual(seed_sm["wall_clock_hours"], 48)
        self.assertEqual(seed_sm["clock_basis"], "self-reported-estimate")
        self.assertEqual(seed_sm["mode"], "agent")
        self.assertEqual(seed["status"], "closed")
        self.assertEqual(seed.get("duration_hours"), 48)

    def test_provider_wildcard_lint(self):
        derived: set[str] = set()
        for run in self.runs:
            provider = run.get("provider")
            self.assertIsInstance(provider, str, run["id"])
            for raw in re.split(r"[^a-z0-9]+", provider.lower()):
                if len(raw) >= 3 and raw not in PROVIDER_STOPWORDS:
                    derived.add(raw)
        self.assertTrue(derived)
        tokens = derived | set(VALIDATOR.PROVIDER_BRAND_DENYLIST)
        self.assertEqual(self.taxonomy.get("provider"), "*")

        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for key, item in value.items():
                    if isinstance(key, str):
                        yield key
                    yield from strings(item)
            elif isinstance(value, list):
                for item in value:
                    yield from strings(item)

        def contains_token(text: str, token: str) -> bool:
            return (
                re.search(
                    rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text.lower()
                )
                is not None
            )

        for text in strings(self.taxonomy):
            for token in tokens:
                self.assertFalse(
                    contains_token(text, token),
                    f"provider token {token!r} found in taxonomy string {text!r}",
                )
        vocabulary = sorted(
            COST_BASIS
            | CLOCK_BASIS
            | MODES
            | PARALLEL_LABELS
            | METER_KINDS
            | VALUE_KINDS
            | GRANT_SOURCES
            | STATUSES
        )
        for text in vocabulary:
            for token in tokens:
                self.assertFalse(
                    contains_token(text, token),
                    f"provider token {token!r} found in vocabulary {text!r}",
                )
        for run in self.runs:
            sm = run["standard_metrics"]
            for token in tokens:
                self.assertFalse(
                    contains_token(sm["parallelization"], token),
                    f"provider token {token!r} found in parallelization for {run['id']}",
                )
            for key, value in sm.items():
                if isinstance(value, str):
                    for token in tokens:
                        self.assertFalse(
                            contains_token(value, token),
                            f"provider token {token!r} found in {key} for {run['id']}",
                        )


class ValidatorMutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json(MANIFEST_PATH)
        cls.taxonomy = load_json(TAXONOMY_PATH)
        cls.runs = []
        for rel in cls.manifest["runs"]:
            cls.runs.append(load_json(resolve_dataset_path(DATA, rel)))
        cls.runs_by_id = {run["id"]: run for run in cls.runs}
        cls.limits = cls.manifest["limits"]
        cls.seed = cls.runs_by_id["veigapunk-kimi-200-usd-48h"]
        cls.xai = cls.runs_by_id["veigapunk-xai-api-groknight-300usd"]

    def _temp_dataset(self, taxonomy=None, extra_run=None, manifest_patch=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name) / "data"
        base.mkdir(parents=True)
        manifest = copy.deepcopy(self.manifest)
        original_paths = list(manifest["runs"])
        manifest["taxonomy"] = "categories.json"
        manifest["runs"] = [Path(rel).name for rel in original_paths]
        if manifest_patch:
            manifest_patch(manifest)
        for rel in original_paths:
            src = resolve_dataset_path(DATA, rel)
            (base / Path(rel).name).write_bytes(src.read_bytes())
        if extra_run is not None:
            rel, run = extra_run
            manifest["runs"].append(rel)
            (base / Path(rel).name).write_text(
                json.dumps(run, indent=2), encoding="utf-8"
            )
        (base / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        taxonomy_obj = taxonomy if taxonomy is not None else self.taxonomy
        taxonomy_path = base / "categories.json"
        taxonomy_path.write_text(
            json.dumps(taxonomy_obj, indent=2), encoding="utf-8"
        )
        return base, taxonomy_path

    def test_qualification_gate_mutations(self):
        self.assertEqual(
            VALIDATOR.validate_run(self.seed, self.taxonomy, self.limits), []
        )
        for granted, source in ((False, "platform"), (True, "gifted"), (True, "none")):
            run = copy.deepcopy(self.seed)
            run["standard_metrics"]["subscription_granted"] = granted
            run["standard_metrics"]["subscription_grant_source"] = source
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(errors, (granted, source))
            self.assertTrue(
                any("qualify" in error or "platform" in error for error in errors),
                errors,
            )
        run = copy.deepcopy(self.seed)
        run["standard_metrics"]["subscription_grant_source"] = "bogus"
        self.assertTrue(
            VALIDATOR.validate_run(run, self.taxonomy, self.limits)
        )

    def test_api_ceiling_and_legacy_flag_mutations(self):
        limits = {"api_run_ceiling_usd": 200}
        self.assertEqual(
            VALIDATOR.validate_run(self.xai, self.taxonomy, limits), []
        )
        over_no_flag = copy.deepcopy(self.xai)
        over_no_flag.pop("legacy_over_ceiling", None)
        errors = VALIDATOR.validate_run(over_no_flag, self.taxonomy, limits)
        self.assertTrue(any("ceiling" in error for error in errors), errors)

        in_ceiling_with_flag = copy.deepcopy(self.xai)
        in_ceiling_with_flag["budget_usd"] = 200
        in_ceiling_with_flag["standard_metrics"]["budget_usd"] = 200
        errors = VALIDATOR.validate_run(
            in_ceiling_with_flag, self.taxonomy, limits
        )
        self.assertTrue(
            any("legacy_over_ceiling" in error for error in errors), errors
        )

        in_ceiling_no_flag = copy.deepcopy(in_ceiling_with_flag)
        in_ceiling_no_flag.pop("legacy_over_ceiling", None)
        self.assertEqual(
            VALIDATOR.validate_run(in_ceiling_no_flag, self.taxonomy, limits), []
        )

        non_api_flag = copy.deepcopy(self.seed)
        non_api_flag["legacy_over_ceiling"] = True
        errors = VALIDATOR.validate_run(non_api_flag, self.taxonomy, limits)
        self.assertTrue(
            any("legacy_over_ceiling" in error for error in errors), errors
        )

    def test_manifest_validation_mutations(self):
        base = DATA
        self.assertEqual(
            VALIDATOR.validate_manifest(self.manifest, base, TAXONOMY_PATH)[0], []
        )
        missing_taxonomy = copy.deepcopy(self.manifest)
        missing_taxonomy.pop("taxonomy", None)
        errors, _ = VALIDATOR.validate_manifest(
            missing_taxonomy, base, TAXONOMY_PATH
        )
        self.assertTrue(any("taxonomy" in error for error in errors), errors)

        missing_rules = copy.deepcopy(self.manifest)
        missing_rules.pop("rules", None)
        errors, _ = VALIDATOR.validate_manifest(
            missing_rules, base, TAXONOMY_PATH
        )
        self.assertTrue(any("qualification" in error for error in errors), errors)

        bad_ceiling = copy.deepcopy(self.manifest)
        bad_ceiling["limits"]["api_run_ceiling_usd"] = 0
        errors, _ = VALIDATOR.validate_manifest(
            bad_ceiling, base, TAXONOMY_PATH
        )
        self.assertTrue(
            any("api_run_ceiling_usd" in error for error in errors), errors
        )

        bad_basis = copy.deepcopy(self.manifest)
        bad_basis["limits"]["api_run_ceiling_basis"] = ""
        errors, _ = VALIDATOR.validate_manifest(
            bad_basis, base, TAXONOMY_PATH
        )
        self.assertTrue(
            any("api_run_ceiling_basis" in error for error in errors), errors
        )

        missing_run = copy.deepcopy(self.manifest)
        missing_run["runs"].append("data/run-does-not-exist.json")
        errors, _ = VALIDATOR.validate_manifest(
            missing_run, base, TAXONOMY_PATH
        )
        self.assertTrue(any("does not resolve" in error for error in errors), errors)

    def test_dynamic_category_creation_in_memory_and_dataset(self):
        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["experiment"] = {
            "label": "Experiment",
            "description": "A new category created without renderer changes.",
            "order": 70,
            "status": "active",
            "aliases": ["trials"],
            "variants": {
                "controlled-run": {
                    "label": "Controlled run",
                    "description": "Single controlled experimental run.",
                    "order": 10,
                    "status": "active",
                    "aliases": [],
                }
            },
        }
        self.assertEqual(VALIDATOR.validate_taxonomy(taxonomy), [])
        synthetic = copy.deepcopy(self.seed)
        synthetic["id"] = "synthetic-experiment-run"
        synthetic["category"] = "experiment"
        synthetic["category_variant"] = "controlled-run"
        self.assertEqual(VALIDATOR.validate_run(synthetic, taxonomy), [])

        base, taxonomy_path = self._temp_dataset(
            taxonomy=taxonomy,
            extra_run=("run-synthetic-experiment.json", synthetic),
        )
        errors, summary = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertEqual(errors, [])
        self.assertEqual(summary["runs"], 10)
        self.assertEqual(summary["categories"], 7)
        self.assertEqual(summary["variants"], 9)
        self.assertEqual(summary["errors"], 0)

    def test_proposed_variant_cannot_hold_run(self):
        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["seed"]["variants"]["proposed-mode"] = {
            "label": "Proposed mode",
            "description": "Planned variant with no runs yet.",
            "order": 20,
            "status": "proposed",
            "aliases": [],
        }
        self.assertEqual(VALIDATOR.validate_taxonomy(taxonomy), [])
        run = copy.deepcopy(self.seed)
        run["category_variant"] = "proposed-mode"
        errors = VALIDATOR.validate_run(run, taxonomy)
        self.assertTrue(any("proposed" in error for error in errors), errors)

        base, taxonomy_path = self._temp_dataset(taxonomy=taxonomy)
        errors, summary = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertEqual(errors, [])
        self.assertEqual(summary["variants"], 9)

    def test_deprecated_lifecycle(self):
        taxonomy = copy.deepcopy(self.taxonomy)
        seed_variants = taxonomy["categories"]["seed"]["variants"]
        seed_variants["replacement-burn"] = {
            "label": "Replacement burn",
            "description": "Active replacement variant.",
            "order": 20,
            "status": "active",
            "aliases": [],
        }
        variant = seed_variants["subscription-burn"]
        variant["status"] = "deprecated"
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("deprecated_at" in error for error in errors), errors)
        self.assertTrue(
            any("deprecation_reason" in error for error in errors), errors
        )
        variant["deprecated_at"] = "2026-12-16"
        variant["deprecation_reason"] = "Replaced by a newer variant."
        self.assertEqual(VALIDATOR.validate_taxonomy(taxonomy), [])
        variant["replaced_by"] = "replacement-burn"
        self.assertEqual(VALIDATOR.validate_taxonomy(taxonomy), [])
        variant["replaced_by"] = "goal-swarm"
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("replaced_by" in error for error in errors), errors)
        variant["replaced_by"] = "subscription-burn"
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("replaced_by" in error for error in errors), errors)
        variant["replaced_by"] = "replacement-burn"

        run = copy.deepcopy(self.seed)
        errors = VALIDATOR.validate_run(run, taxonomy)
        self.assertTrue(any("active" in error for error in errors), errors)

        active_with_deprecation = copy.deepcopy(self.taxonomy)
        active_with_deprecation["categories"]["seed"]["variants"][
            "subscription-burn"
        ]["deprecated_at"] = "2026-12-16"
        errors = VALIDATOR.validate_taxonomy(active_with_deprecation)
        self.assertTrue(
            any("deprecated_at" in error for error in errors), errors
        )

        category_deprecation = copy.deepcopy(self.taxonomy)
        category_deprecation["categories"]["seed"]["deprecation_reason"] = "Old"
        errors = VALIDATOR.validate_taxonomy(category_deprecation)
        self.assertTrue(
            any("deprecation_reason" in error for error in errors), errors
        )

    def test_duplicate_slug_and_alias_rejected(self):
        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["seed"]["aliases"] = ["oneshot"]
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("duplicate" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["seed"]["variants"]["subscription-burn"][
            "aliases"
        ] = ["fleet"]
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("duplicate" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["fleet"]["variants"]["burst-swarm"] = {
            "label": "Duplicate",
            "description": "Duplicate variant slug across categories.",
            "order": 30,
            "status": "active",
            "aliases": [],
        }
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("duplicate" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["seed"]["variants"]["Bad_Slug"] = {
            "label": "Bad",
            "description": "Invalid slug.",
            "order": 30,
            "status": "active",
            "aliases": [],
        }
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("slug" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"]["seed"]["aliases"] = ["Not A Slug"]
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("alias" in error or "slug" in error for error in errors), errors)


class _BoardHtmlParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids: dict[str, dict[str, str | None]] = {}
        self.board_headers: list[str] = []
        self._in_board_table = False
        self._in_thead = False
        self._in_th = False
        self._th_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs_map = dict(attrs)
        if attrs_map.get("id"):
            self.ids.setdefault(attrs_map["id"], attrs_map)
        if tag == "table" and "board" in (attrs_map.get("class") or "").split():
            self._in_board_table = True
        elif tag == "thead" and self._in_board_table:
            self._in_thead = True
        elif tag == "th" and self._in_thead:
            self._in_th = True
            self._th_text = []

    def handle_endtag(self, tag):
        if tag == "th" and self._in_th:
            self._in_th = False
            text = re.sub(r"\s+", " ", "".join(self._th_text)).strip()
            self.board_headers.append(text)
        elif tag == "thead" and self._in_thead:
            self._in_thead = False
        elif tag == "table" and self._in_board_table:
            self._in_board_table = False

    def handle_data(self, data):
        if self._in_th:
            self._th_text.append(data)


NODE_HARNESS = r"""
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const board = await import(pathToFileURL(process.env.BOARD_JS).href);
const required = [
  "categoryLabel",
  "variantLabel",
  "formatBudgetCell",
  "formatClockCell",
  "formatParallelCell",
  "formatMeterCell",
  "formatValueCell",
  "boardFilters",
  "matchRun",
  "parseBoardHash",
  "serializeBoardHash",
];
for (const name of required) {
  assert.equal(typeof board[name], "function", `board.js must export function ${name}`);
}

const taxonomy = {
  schema: "speedrun.categories/1",
  provider: "*",
  qualification:
    "A run qualifies only when its subscription was granted by the platform itself — not gifted.",
  categories: {
    oneshot: {
      label: "Oneshot",
      description: "Single short-lived launch.",
      order: 20,
      status: "active",
      aliases: ["single-shot"],
      variants: {
        "goal-swarm": {
          label: "Goal swarm",
          description: "Autonomous goal-loop swarm.",
          order: 20,
          status: "active",
          aliases: ["goal-loop"],
        },
      },
    },
    fleet: {
      label: "Fleet",
      description: "Multi-seat contact fleet.",
      order: 30,
      status: "active",
      aliases: ["fleets"],
      variants: {
        "quota-fleet": {
          label: "Quota fleet",
          description: "Quota fleet.",
          order: 10,
          status: "active",
          aliases: ["quota"],
        },
        "budget-fleet": {
          label: "Budget fleet",
          description: "Budget fleet.",
          order: 20,
          status: "active",
          aliases: [],
        },
      },
    },
  },
};

function makeRun(smOverrides = {}, topOverrides = {}) {
  const sm = {
    cost_basis: "prepaid-subscription-fee",
    budget_usd: 99,
    wall_clock_hours: 26.09,
    clock_basis: "measured-at-close",
    mode: "agent",
    parallelization: "8 L1 seats · up to 16 L2 per L1",
    parallel_units: 8,
    parallel_unit_label: "l1-seats",
    meter_kind: "monthly-included",
    meter_used_percent: 79.001,
    meter_window_minutes: null,
    tokens_total: 5600000000,
    value_usd: 1515,
    value_kind: "measured-savings",
    subscription_granted: true,
    subscription_grant_source: "platform",
    status: "closed",
    ...smOverrides,
  };
  return {
    id: "synthetic-run",
    provider: "*",
    category: "fleet",
    category_variant: "quota-fleet",
    status: sm.status,
    budget_usd: sm.budget_usd,
    ...topOverrides,
    standard_metrics: sm,
  };
}

function stringResults(fn, run) {
  const candidates = [
    () => fn(run),
    () => fn(run, taxonomy),
    () => fn(run.standard_metrics, run, taxonomy),
    () => fn(run.standard_metrics),
  ];
  const out = [];
  for (const call of candidates) {
    try {
      const value = call();
      if (typeof value === "string") out.push(value);
    } catch (_) {}
  }
  return out;
}

function assertRender(fn, run, predicate, label) {
  const results = stringResults(fn, run);
  assert.ok(results.length > 0, `${label}: no string result`);
  assert.ok(
    results.some(predicate),
    `${label}: got ${JSON.stringify(results)}`
  );
}

const freeRun = makeRun(
  {
    cost_basis: "free-tier",
    budget_usd: 0,
    wall_clock_hours: null,
    clock_basis: null,
    parallel_units: null,
    parallel_unit_label: null,
    meter_kind: "free-quota",
    meter_used_percent: null,
    value_usd: null,
    value_kind: null,
    status: "live",
  },
  { status: "live" }
);
assertRender(
  board.formatBudgetCell,
  freeRun,
  (v) => v.trim() === "$0 · free tier",
  "free-tier budget"
);
assertRender(
  board.formatClockCell,
  freeRun,
  (v) => v.trim() === "—",
  "null clock"
);
assertRender(
  board.formatMeterCell,
  freeRun,
  (v) => v.trim() === "free quota",
  "free-quota meter without percent"
);
assertRender(
  board.formatValueCell,
  freeRun,
  (v) => v.trim() === "—",
  "null value"
);

const prepaidRun = makeRun({ budget_usd: 99 }, { budget_usd: 99 });
assertRender(
  board.formatBudgetCell,
  prepaidRun,
  (v) => v.trim() === "$99 · prepaid sub",
  "prepaid budget"
);

const apiCapRun = makeRun(
  {
    cost_basis: "usd-api-cap",
    budget_usd: 200,
    meter_kind: "api-budget",
    meter_used_percent: 0,
  },
  { budget_usd: 200 }
);
assertRender(
  board.formatBudgetCell,
  apiCapRun,
  (v) => v.trim() === "$200 · API cap",
  "API cap budget"
);
assertRender(
  board.formatMeterCell,
  apiCapRun,
  (v) => v.includes("0%"),
  "zero meter percent"
);
assertRender(
  board.formatParallelCell,
  apiCapRun,
  (v) => v.includes("8") && !/undefined|NaN|null/.test(v),
  "parallel cell"
);

const legacyRun = makeRun(
  {
    cost_basis: "usd-api-cap",
    budget_usd: 300,
    meter_kind: "api-budget",
    meter_used_percent: 0,
  },
  { budget_usd: 300, legacy_over_ceiling: true }
);
assertRender(
  board.formatBudgetCell,
  legacyRun,
  (v) => v.trim() === "$300 · API cap · over ceiling (legacy)",
  "legacy over-ceiling budget"
);

const unknownPaidRun = makeRun(
  {
    cost_basis: "paid-plan-price-unknown",
    budget_usd: null,
    wall_clock_hours: null,
    clock_basis: null,
    parallel_units: null,
    parallel_unit_label: null,
    meter_kind: null,
    meter_used_percent: null,
    value_usd: null,
    value_kind: null,
  },
  { budget_usd: null }
);
assertRender(
  board.formatBudgetCell,
  unknownPaidRun,
  (v) => v.trim() === "paid plan · price n/a",
  "unknown paid plan budget"
);
assertRender(
  board.formatMeterCell,
  unknownPaidRun,
  (v) => v.trim() === "—",
  "null meter kind"
);

const measuredRun = makeRun({
  value_usd: 1515,
  value_kind: "measured-savings",
});
assertRender(
  board.formatValueCell,
  measuredRun,
  (v) => v.includes("measured") && /1,?515/.test(v),
  "measured savings value"
);
const extrapolatedRun = makeRun({
  value_usd: 4519,
  value_kind: "extrapolated-savings",
});
assertRender(
  board.formatValueCell,
  extrapolatedRun,
  (v) => v.includes("projected"),
  "extrapolated savings value"
);
const expectedRun = makeRun({
  value_usd: 5000,
  value_kind: "expected-claim",
});
assertRender(
  board.formatValueCell,
  expectedRun,
  (v) => v.includes("expected claim"),
  "expected claim value"
);
const zeroValueRun = makeRun({
  value_usd: 0,
  value_kind: "measured-savings",
});
assertRender(
  board.formatValueCell,
  zeroValueRun,
  (v) => v.includes("$0") && v.includes("measured"),
  "zero measured value"
);

const cursorRun = makeRun({});
assertRender(
  board.formatClockCell,
  cursorRun,
  (v) => v.trim() !== "—" && /26/.test(v) && !/undefined|NaN|null/.test(v),
  "measured close clock"
);
assertRender(
  board.formatMeterCell,
  cursorRun,
  (v) => v.includes("%") && v.includes("79"),
  "meter percent"
);

const seedRun = makeRun({
  wall_clock_hours: 48,
  clock_basis: "self-reported-estimate",
});
assertRender(
  board.formatClockCell,
  seedRun,
  (v) => v.trim() !== "—" && /\d/.test(v) && !/undefined|NaN|null/.test(v),
  "self-reported clock"
);

function anyResult(candidates, predicate, label) {
  const out = [];
  for (const call of candidates) {
    try {
      const value = call();
      if (value !== undefined) out.push(value);
    } catch (_) {}
  }
  assert.ok(
    out.some(predicate),
    `${label}: got ${JSON.stringify(out)}`
  );
}

anyResult(
  [
    () => board.categoryLabel("fleet", taxonomy),
    () => board.categoryLabel(taxonomy, "fleet"),
    () => board.categoryLabel("fleet", taxonomy.categories),
    () => board.categoryLabel(taxonomy.categories, "fleet"),
  ],
  (v) => typeof v === "string" && v.trim() === "Fleet",
  "category label"
);
anyResult(
  [
    () => board.variantLabel("fleet", "quota-fleet", taxonomy),
    () => board.variantLabel("quota-fleet", taxonomy),
    () => board.variantLabel(taxonomy, "fleet", "quota-fleet"),
    () => board.variantLabel(taxonomy, "quota-fleet"),
    () => board.variantLabel("quota-fleet", "fleet", taxonomy),
    () => board.variantLabel("fleet", "quota-fleet", taxonomy.categories),
    () => board.variantLabel(taxonomy.categories, "fleet", "quota-fleet"),
  ],
  (v) => typeof v === "string" && v.trim() === "Quota fleet",
  "variant label"
);

function normalizeFilters(result) {
  if (!result || typeof result !== "object") return null;
  if (!("category" in result) && !("variant" in result)) return null;
  return {
    category: result.category || null,
    variant: result.variant || null,
  };
}

function parseResults(hash) {
  const bareHash = hash.replace(/^#/, "");
  const attempts = [
    () => board.parseBoardHash(hash, taxonomy),
    () => board.parseBoardHash(taxonomy, hash),
    () => board.parseBoardHash(bareHash, taxonomy),
    () => board.parseBoardHash(taxonomy, bareHash),
  ];
  const out = [];
  for (const call of attempts) {
    try {
      const result = call();
      const filters = normalizeFilters(result);
      if (filters) {
        out.push(filters);
      } else if (
        result === null ||
        result === undefined ||
        result === "" ||
        (typeof result === "object" && Object.keys(result).length === 0)
      ) {
        out.push({ category: null, variant: null });
      }
    } catch (_) {}
  }
  return out;
}

const canonical = parseResults("#board?category=fleet&variant=quota-fleet");
assert.ok(
  canonical.some((f) => f.category === "fleet" && f.variant === "quota-fleet"),
  `parse canonical hash: ${JSON.stringify(canonical)}`
);
const aliasParsed = parseResults("#board?category=fleets&variant=quota");
assert.ok(
  aliasParsed.some((f) => f.category === "fleet" && f.variant === "quota-fleet"),
  `parse alias hash: ${JSON.stringify(aliasParsed)}`
);
const unknownParsed = parseResults("#board?category=bogus&variant=also-bogus");
assert.ok(
  unknownParsed.length > 0 &&
    unknownParsed.every((f) => !f.category && !f.variant),
  `parse unknown hash: ${JSON.stringify(unknownParsed)}`
);
const otherParsed = parseResults("#thesis");
assert.ok(
  otherParsed.length > 0 &&
    otherParsed.every((f) => !f.category && !f.variant),
  `parse other hash: ${JSON.stringify(otherParsed)}`
);

function serializeResults(filters) {
  const attempts = [
    () => board.serializeBoardHash(filters, taxonomy),
    () => board.serializeBoardHash(filters),
    () => board.serializeBoardHash(filters.category, filters.variant, taxonomy),
    () => board.serializeBoardHash(filters.category, filters.variant),
  ];
  const out = [];
  for (const call of attempts) {
    try {
      const result = call();
      if (typeof result === "string") out.push(result);
    } catch (_) {}
  }
  return out;
}

const serialized = serializeResults({ category: "fleet", variant: "quota-fleet" });
const goodSerialized = serialized.find(
  (s) =>
    s.includes("#board") &&
    s.includes("category=fleet") &&
    s.includes("variant=quota-fleet")
);
assert.ok(
  goodSerialized !== undefined,
  `serialize canonical hash: ${JSON.stringify(serialized)}`
);
const roundtrip = parseResults(goodSerialized);
assert.ok(
  roundtrip.some((f) => f.category === "fleet" && f.variant === "quota-fleet"),
  `roundtrip hash: ${JSON.stringify(roundtrip)}`
);
const emptySerialized = serializeResults({ category: null, variant: null });
assert.ok(
  emptySerialized.some(
    (s) =>
      (s.trim() === "#board" || s.trim() === "#board?" || s.trim() === "") &&
      !s.includes("category=")
  ),
  `serialize empty hash: ${JSON.stringify(emptySerialized)}`
);

function matchResults(run, filters) {
  const runFirst = [
    () => board.matchRun(run, filters, taxonomy),
    () => board.matchRun(run, filters),
  ];
  let out = [];
  for (const call of runFirst) {
    try {
      const value = call();
      if (typeof value === "boolean") out.push(value);
    } catch (_) {}
  }
  if (out.length) return out;
  for (const call of [
    () => board.matchRun(filters, run),
    () => board.matchRun(filters, run, taxonomy),
  ]) {
    try {
      const value = call();
      if (typeof value === "boolean") out.push(value);
    } catch (_) {}
  }
  return out;
}

const quotaRun = makeRun(
  {},
  { category: "fleet", category_variant: "quota-fleet" }
);
const budgetRun = makeRun(
  {},
  { category: "fleet", category_variant: "budget-fleet" }
);
const oneshotRun = makeRun(
  {},
  { category: "oneshot", category_variant: "goal-swarm" }
);
for (const emptyFilters of [{}, { category: null, variant: null }]) {
  const results = matchResults(quotaRun, emptyFilters);
  assert.ok(
    results.length > 0 && results.every((v) => v === true),
    `match empty ${JSON.stringify(emptyFilters)}: ${JSON.stringify(results)}`
  );
}
const fleetResults = matchResults(quotaRun, { category: "fleet", variant: null });
assert.ok(
  fleetResults.length > 0 && fleetResults.every((v) => v === true),
  `match category fleet: ${JSON.stringify(fleetResults)}`
);
const nonFleetResults = matchResults(oneshotRun, { category: "fleet", variant: null });
assert.ok(
  nonFleetResults.length > 0 && nonFleetResults.every((v) => v === false),
  `reject other category: ${JSON.stringify(nonFleetResults)}`
);
const variantResults = matchResults(budgetRun, {
  category: "fleet",
  variant: "budget-fleet",
});
assert.ok(
  variantResults.length > 0 && variantResults.every((v) => v === true),
  `match variant: ${JSON.stringify(variantResults)}`
);
const wrongVariantResults = matchResults(quotaRun, {
  category: "fleet",
  variant: "budget-fleet",
});
assert.ok(
  wrongVariantResults.length > 0 &&
    wrongVariantResults.every((v) => v === false),
  `reject other variant: ${JSON.stringify(wrongVariantResults)}`
);
"""


class HtmlJsContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = INDEX_HTML.read_text(encoding="utf-8")
        cls.main_js = MAIN_JS.read_text(encoding="utf-8")
        cls.board_js = BOARD_JS.read_text(encoding="utf-8")
        parser = _BoardHtmlParser()
        parser.feed(cls.html)
        parser.close()
        cls.parser = parser

    def test_board_table_has_11_standard_headers(self):
        self.assertEqual(
            self.parser.board_headers,
            [
                "#",
                "Runner",
                "Provider",
                "Category",
                "Budget",
                "Clock",
                "Mode",
                "Parallel",
                "Meter",
                "Value",
                "Status",
            ],
        )

    def test_required_dom_ids_and_aria_attributes(self):
        required_ids = {
            "board-filters",
            "board-category-chips",
            "board-variant-chips",
            "board-filter-status",
            "board-empty",
            "taxonomy",
            "taxonomy-body",
        }
        missing = required_ids - set(self.parser.ids)
        self.assertFalse(missing, f"missing ids: {sorted(missing)}")
        self.assertEqual(
            self.parser.ids["board-variant-chips"].get("role"), "group"
        )
        self.assertEqual(
            self.parser.ids["board-filter-status"].get("aria-live"), "polite"
        )

    def test_no_stale_copy_in_index(self):
        self.assertNotIn("Eight runs", self.html)
        self.assertNotIn("$4,519 API @ close", self.html)

    def test_main_js_imports_board_and_standard_fields(self):
        self.assertRegex(
            self.main_js,
            r"""from\s+["'][^"']*board\.js["']|import\s*\(\s*["'][^"']*board\.js["']""",
        )
        self.assertIn("standard_metrics", self.main_js)
        self.assertIn("category_variant", self.main_js)
        self.assertIn("taxonomy", self.main_js + self.board_js)
        self.assertIn("board-variant", self.main_js + self.board_js)

    def test_node_syntax_check(self):
        node = find_node()
        self.assertIsNotNone(node, "node executable not found")
        for path in (MAIN_JS, BOARD_JS):
            proc = subprocess.run(
                [node, "--check", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"node --check {path.name} failed:\n{proc.stdout}\n{proc.stderr}",
            )

    def test_board_js_pure_helpers(self):
        node = find_node()
        self.assertIsNotNone(node, "node executable not found")
        proc = subprocess.run(
            [node, "--input-type=module", "-e", NODE_HARNESS],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "BOARD_JS": str(BOARD_JS)},
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"board.js helper checks failed:\n{proc.stdout}\n{proc.stderr}",
        )


class DocsCiTests(unittest.TestCase):
    def test_readme_documents_standard_metrics_and_workflow(self):
        text = README.read_text(encoding="utf-8")
        lower = text.lower()
        self.assertNotIn("Eight runs", text)
        self.assertIn("9 runs", text)
        self.assertIn("7 closed", text)
        self.assertIn("1 live", text)
        self.assertIn("1 announced", text)
        self.assertTrue(
            "standard_metrics" in text or "standard metrics" in lower
        )
        self.assertIn("category", lower)
        self.assertIn("variant", lower)
        self.assertIn("platform", lower)
        self.assertIn("gift", lower)
        self.assertIn("api_run_ceiling_usd", text)
        self.assertIn("$200", text)
        self.assertIn("2026-12-16", text)
        self.assertIn("provider", lower)
        self.assertIn("wildcard", lower)
        self.assertIn("validate_board.py", text)
        self.assertIn("tests.test_speedrun_board", text)

    def test_changelog_has_unreleased_entry(self):
        text = CHANGELOG.read_text(encoding="utf-8")
        match = re.search(r"^## Unreleased\s*$(.*?)(?=^## )", text, re.M | re.S)
        self.assertIsNotNone(match, "missing Unreleased section")
        section = match.group(1)
        lower = section.lower()
        self.assertIn("speedrun", lower)
        self.assertTrue(
            "standard_metrics" in section or "standard metrics" in lower
        )
        self.assertIn("categor", lower)
        self.assertTrue(
            "validator" in lower or "validate_board" in lower
        )

    def test_ci_workflows_run_board_tests(self):
        command = "python3 -m unittest -v tests.test_speedrun_board"
        pages = PAGES_WORKFLOW.read_text(encoding="utf-8")
        validate = VALIDATE_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(command, pages)
        self.assertIn(command, validate)
        self.assertLess(
            pages.index(command),
            pages.index("upload-pages-artifact"),
            "pages workflow must run board tests before upload artifact",
        )


if __name__ == "__main__":
    unittest.main()
