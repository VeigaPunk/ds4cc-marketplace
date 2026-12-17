"""Contract tests for the Token Speedrun board: standard metrics, taxonomy, UI/JS."""

from __future__ import annotations

import copy
import functools
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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
GRANT_SOURCES = {"platform", "self-paid", "gifted", "none"}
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
API_CEILING = 200
BOARD_HEADERS = [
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
]

REFERENCE_FIXTURES = None
for _candidate in (
    ROOT.parent / "speedrun-reference" / "fixtures",
    ROOT.parents[1] / "speedrun-reference" / "fixtures",
):
    if _candidate.is_dir():
        REFERENCE_FIXTURES = _candidate
        break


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


def find_chromium() -> str | None:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    for path in (
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
    ):
        if Path(path).is_file():
            return path
    return None


CHROMIUM = find_chromium()


def normalize_ws(value: str) -> str:
    return " ".join(str(value).split())


def iter_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item)


def token_in_text(token: str, text: str) -> bool:
    token = token.lower()
    lowered = text.lower()
    if len(token) >= 4:
        return token in lowered
    return (
        re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", lowered)
        is not None
    )


def first_active_mapping(taxonomy) -> tuple[str, str]:
    for cat, meta in taxonomy.get("categories", {}).items():
        if not isinstance(meta, dict) or meta.get("status") != "active":
            continue
        for variant, vmeta in (meta.get("variants") or {}).items():
            if isinstance(vmeta, dict) and vmeta.get("status") == "active":
                return cat, variant
    raise AssertionError("taxonomy has no active category/variant")


def make_run(
    taxonomy,
    *,
    run_id: str = "synthetic-run",
    category: str | None = None,
    variant: str | None = None,
    provider: str = "*",
    cost_basis: str = "prepaid-subscription-fee",
    budget_usd=50,
    status: str = "closed",
    granted: bool = True,
    source: str = "platform",
    legacy_pre: bool = False,
    legacy_over: bool = False,
    not_a_grant: bool = False,
):
    default_cat, default_variant = first_active_mapping(taxonomy)
    if cost_basis == "usd-api-cap":
        meter_kind = "api-budget"
    elif cost_basis == "free-tier":
        meter_kind = "free-quota"
    elif cost_basis == "paid-plan-price-unknown":
        meter_kind = "weekly-quota"
    else:
        meter_kind = "monthly-included"
    wall_clock = 1.0 if status == "closed" else None
    clock_basis = "measured-at-close" if status == "closed" else None
    sm = {
        "cost_basis": cost_basis,
        "budget_usd": budget_usd,
        "wall_clock_hours": wall_clock,
        "clock_basis": clock_basis,
        "mode": "agent",
        "parallelization": "8 L1 seats",
        "parallel_units": 8,
        "parallel_unit_label": "l1-seats",
        "meter_kind": meter_kind,
        "meter_used_percent": 0,
        "meter_window_minutes": None,
        "tokens_total": None,
        "value_usd": None,
        "value_kind": None,
        "subscription_granted": granted,
        "subscription_grant_source": source,
        "status": status,
    }
    run = {
        "id": run_id,
        "provider": provider,
        "category": category or default_cat,
        "category_variant": variant or default_variant,
        "status": status,
        "budget_usd": budget_usd,
        "standard_metrics": sm,
    }
    if legacy_pre:
        run["legacy_pre_grant_rule"] = True
    if legacy_over:
        run["legacy_over_ceiling"] = True
    if not_a_grant:
        run["not_a_grant"] = True
    return run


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
        taxonomy_rel = self.manifest.get("taxonomy")
        self.assertIsInstance(taxonomy_rel, str)
        self.assertTrue(taxonomy_rel.strip())
        self.assertEqual(
            resolve_dataset_path(DATA, taxonomy_rel).resolve(),
            TAXONOMY_PATH.resolve(),
        )
        rules = self.manifest.get("rules")
        self.assertIsInstance(rules, dict)
        qualification = rules.get("qualification")
        self.assertIsInstance(qualification, str)
        self.assertTrue(qualification.strip())
        self.assertEqual(
            normalize_ws(qualification),
            normalize_ws(self.taxonomy.get("qualification", "")),
        )
        self.assertIn("platform", qualification.lower())
        self.assertIn("gift", qualification.lower())

        limits = self.manifest.get("limits")
        self.assertIsInstance(limits, dict)
        ceiling = limits.get("api_run_ceiling_usd")
        self.assertTrue(is_number(ceiling))
        self.assertEqual(ceiling, API_CEILING)
        basis = limits.get("api_run_ceiling_basis")
        self.assertIsInstance(basis, str)
        self.assertTrue(basis.strip())
        self.assertIn("200", basis)

        self.assertEqual(len(self.runs), len(self.manifest["runs"]))
        self.assertEqual(len(self.runs_by_id), len(self.runs))
        for field in ("featured_run_id", "live_strip_run_id"):
            self.assertIn(self.manifest.get(field), self.runs_by_id, field)

    def test_taxonomy_schema_and_slugs(self):
        self.assertEqual(self.taxonomy.get("schema"), "speedrun.categories/1")
        self.assertEqual(self.taxonomy.get("provider"), "*")
        qualification = self.taxonomy.get("qualification")
        self.assertIsInstance(qualification, str)
        self.assertTrue(qualification.strip())
        self.assertIn("platform", qualification.lower())
        self.assertIn("gift", qualification.lower())
        self.assertEqual(VALIDATOR.validate_taxonomy(self.taxonomy), [])

        names: set[str] = set()
        active_categories = 0
        active_variants = 0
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
            if meta.get("status") == "active":
                active_categories += 1
            for variant, vmeta in meta["variants"].items():
                self.assertRegex(variant, SLUG_RE)
                self.assertNotIn(variant, names)
                names.add(variant)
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
                if vmeta.get("status") == "active":
                    active_variants += 1
        self.assertGreater(active_categories, 0)
        self.assertGreater(active_variants, 0)

    def test_variant_mapping_and_coverage(self):
        counts: Counter[tuple[str, str]] = Counter()
        category_counts: Counter[str] = Counter()
        for run in self.runs:
            run_id = run.get("id")
            key = (run.get("category"), run.get("category_variant"))
            counts[key] += 1
            category_counts[key[0]] += 1
            cat_meta = self.taxonomy["categories"].get(key[0])
            self.assertIsNotNone(cat_meta, run_id)
            self.assertEqual(cat_meta.get("status"), "active", run_id)
            vmeta = cat_meta["variants"].get(key[1])
            self.assertIsNotNone(vmeta, run_id)
            self.assertEqual(vmeta.get("status"), "active", run_id)
            self.assertEqual(
                VALIDATOR.validate_run(run, self.taxonomy, self.limits), [], run_id
            )
        self.assertEqual(sum(counts.values()), len(self.runs))
        for cat, meta in self.taxonomy["categories"].items():
            cat_status = meta.get("status")
            if cat_status in {"proposed", "deprecated"}:
                self.assertEqual(category_counts.get(cat, 0), 0, cat)
            for variant, vmeta in meta["variants"].items():
                count = counts.get((cat, variant), 0)
                if vmeta.get("status") == "active":
                    self.assertGreaterEqual(count, 1, f"{cat}/{variant}")
                else:
                    self.assertEqual(count, 0, f"{cat}/{variant}")

    def test_validator_accepts_dataset_and_cli(self):
        errors, summary = VALIDATOR.validate_dataset(DATA, TAXONOMY_PATH)
        self.assertEqual(errors, [])
        expected_variants = sum(
            len(meta["variants"]) for meta in self.taxonomy["categories"].values()
        )
        self.assertEqual(summary["runs"], len(self.runs))
        self.assertEqual(summary["categories"], len(self.taxonomy["categories"]))
        self.assertEqual(summary["variants"], expected_variants)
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
        self.assertEqual(payload["summary"]["runs"], len(self.runs))

    def test_all_runs_standard_metrics_contract(self):
        ceiling = self.limits.get("api_run_ceiling_usd")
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
                    or (
                        is_number(sm["wall_clock_hours"])
                        and sm["wall_clock_hours"] >= 0
                    )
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
                self.assertIn(sm["status"], STATUSES)
                self.assertEqual(sm["status"], run["status"])
                self.assertEqual(sm["budget_usd"], run["budget_usd"])

                self.assertIsInstance(sm["subscription_granted"], bool)
                self.assertIn(sm["subscription_grant_source"], GRANT_SOURCES)
                source = sm["subscription_grant_source"]
                granted = sm["subscription_granted"]
                legacy_pre = run.get("legacy_pre_grant_rule") is True
                self.assertNotEqual(source, "gifted", run_id)
                if source == "platform":
                    self.assertIs(granted, True, run_id)
                    self.assertFalse(legacy_pre, run_id)
                    self.assertIsNot(run.get("not_a_grant"), True, run_id)
                else:
                    self.assertIn(source, {"self-paid", "none"}, run_id)
                    self.assertIs(granted, False, run_id)
                    self.assertTrue(legacy_pre, run_id)
                if legacy_pre:
                    self.assertIs(granted, False, run_id)
                    self.assertIn(source, {"self-paid", "none"}, run_id)

                budget = sm["budget_usd"]
                if sm["cost_basis"] == "free-tier":
                    self.assertTrue(is_number(budget) and budget == 0, run_id)
                elif sm["cost_basis"] == "paid-plan-price-unknown":
                    self.assertIsNone(budget, run_id)
                else:
                    self.assertTrue(is_number(budget) and budget > 0, run_id)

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
                if sm["status"] in {"live", "announced"}:
                    self.assertIsNone(sm["wall_clock_hours"])

                if sm["cost_basis"] == "usd-api-cap":
                    if is_number(budget) and budget > ceiling:
                        self.assertIs(run.get("legacy_over_ceiling"), True, run_id)
                    else:
                        self.assertIsNot(run.get("legacy_over_ceiling"), True, run_id)
                else:
                    self.assertIsNot(run.get("legacy_over_ceiling"), True, run_id)

    def test_evidence_spot_checks(self):
        codex = self.runs_by_id.get("veigapunk-codex-ultra-oauth-20x-2026-08-24")
        if codex is not None:
            codex_sm = codex["standard_metrics"]
            self.assertEqual(codex_sm["wall_clock_hours"], 1.02)
            self.assertEqual(codex_sm["clock_basis"], "goal-clock")
            self.assertEqual(codex_sm["meter_used_percent"], 60)
            self.assertEqual(codex_sm["meter_window_minutes"], 10080)
            self.assertEqual(codex_sm["tokens_total"], 46397151)

        cursor = self.runs_by_id.get("veigapunk-cursor-ultra-ufo-core-2026-08-25")
        if cursor is not None:
            cursor_sm = cursor["standard_metrics"]
            self.assertEqual(cursor_sm["wall_clock_hours"], 26.09)
            self.assertEqual(cursor_sm["clock_basis"], "measured-at-close")
            self.assertEqual(cursor_sm["meter_used_percent"], 79.001)
            self.assertEqual(cursor_sm["tokens_total"], 5600000000)
            self.assertEqual(cursor_sm["value_usd"], 1515)
            self.assertEqual(cursor_sm["value_kind"], "measured-savings")
            self.assertEqual(cursor_sm["parallel_units"], 28)
            self.assertEqual(cursor_sm["parallel_unit_label"], "peers")

        supergrok = self.runs_by_id.get("veigapunk-supergrok-oauth-groknight-2026-09-13")
        if supergrok is not None:
            supergrok_sm = supergrok["standard_metrics"]
            self.assertEqual(supergrok_sm["wall_clock_hours"], 4.39)
            self.assertEqual(supergrok_sm["meter_used_percent"], 100)
            self.assertEqual(supergrok_sm["meter_window_minutes"], 10080)
            self.assertEqual(supergrok_sm["value_usd"], 5000)
            self.assertEqual(supergrok_sm["value_kind"], "expected-claim")
            self.assertEqual(supergrok_sm["parallel_units"], 8)
            self.assertEqual(supergrok_sm["parallel_unit_label"], "l1-seats")

        swe2 = self.runs_by_id.get("veigapunk-swe2-groknight")
        if swe2 is not None:
            swe2_sm = swe2["standard_metrics"]
            self.assertEqual(swe2_sm["wall_clock_hours"], 10.94)
            self.assertEqual(swe2_sm["meter_used_percent"], 45)
            self.assertEqual(swe2_sm["value_usd"], 16183)
            self.assertEqual(swe2_sm["value_kind"], "expected-claim")
            self.assertEqual(swe2_sm["parallel_units"], 8)
            self.assertEqual(swe2_sm["parallel_unit_label"], "l1-seats")

        xai = self.runs_by_id.get("veigapunk-xai-api-groknight-300usd")
        if xai is not None:
            xai_sm = xai["standard_metrics"]
            self.assertEqual(xai["budget_usd"], 300)
            self.assertEqual(xai_sm["budget_usd"], 300)
            self.assertEqual(xai_sm["cost_basis"], "usd-api-cap")
            self.assertEqual(xai_sm["wall_clock_hours"], 0.25)
            self.assertEqual(xai_sm["meter_used_percent"], 0)
            self.assertIs(xai.get("legacy_over_ceiling"), True)

        tp = self.runs_by_id.get("veigapunk-tp-infnet-crossbreed-avalanche-2026-08-27")
        if tp is not None:
            tp_sm = tp["standard_metrics"]
            self.assertEqual(tp_sm["wall_clock_hours"], 2)
            self.assertEqual(tp_sm["clock_basis"], "declared-window")
            self.assertEqual(tp_sm["meter_used_percent"], 31.4)
            self.assertEqual(tp_sm["parallel_units"], 16)
            self.assertEqual(tp_sm["parallel_unit_label"], "l1-seats")

        debate = self.runs_by_id.get("veigapunk-grokbot-qa-debate-2026-09-15")
        if debate is not None:
            debate_sm = debate["standard_metrics"]
            self.assertEqual(debate_sm["budget_usd"], 0)
            self.assertEqual(debate_sm["cost_basis"], "free-tier")
            self.assertIsNone(debate_sm["wall_clock_hours"])
            self.assertIsNone(debate_sm["clock_basis"])
            self.assertEqual(debate_sm["mode"], "debate")
            self.assertEqual(debate_sm["parallel_units"], 6)
            self.assertEqual(debate_sm["parallel_unit_label"], "satellites")
            self.assertEqual(debate["status"], "announced")

        company = self.runs_by_id.get("poteto-grokbot-company-2026-09-15")
        if company is not None:
            company_sm = company["standard_metrics"]
            self.assertEqual(company_sm["budget_usd"], 0)
            self.assertEqual(company_sm["cost_basis"], "free-tier")
            self.assertIsNone(company_sm["wall_clock_hours"])
            self.assertIsNone(company_sm["clock_basis"])
            self.assertEqual(company_sm["mode"], "company")
            self.assertIsNone(company_sm["parallel_units"])
            self.assertIsNone(company_sm["parallel_unit_label"])
            self.assertEqual(company["status"], "live")

        seed = self.runs_by_id.get("veigapunk-kimi-200-usd-48h")
        if seed is not None:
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
        self.assertEqual(self.taxonomy.get("provider"), "*")
        derived: set[str] = set()
        for run in self.runs:
            provider = run.get("provider")
            self.assertIsInstance(provider, str, run["id"])
            for raw in re.split(r"[^a-z0-9]+", provider.lower()):
                if len(raw) >= 3 and raw not in PROVIDER_STOPWORDS:
                    derived.add(raw)
        tokens = derived | set(VALIDATOR.PROVIDER_BRAND_DENYLIST)
        self.assertTrue(tokens)
        for text in iter_strings(self.taxonomy):
            for token in tokens:
                self.assertFalse(
                    token_in_text(token, text),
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
                    token_in_text(token, text),
                    f"provider token {token!r} found in vocabulary {text!r}",
                )
        for run in self.runs:
            sm = run["standard_metrics"]
            for key, value in sm.items():
                if isinstance(value, str):
                    for token in tokens:
                        self.assertFalse(
                            token_in_text(token, value),
                            f"provider token {token!r} found in {key} for {run['id']}",
                        )
        self.assertEqual(
            VALIDATOR.provider_vocabulary_errors(self.taxonomy, self.runs), []
        )

    @unittest.skipUnless(REFERENCE_FIXTURES is not None, "reference fixture dataset not present")
    def test_reference_fixtures_validate(self):
        fixture_manifest = load_json(REFERENCE_FIXTURES / "manifest.json")
        errors, summary = VALIDATOR.validate_dataset(REFERENCE_FIXTURES, TAXONOMY_PATH)
        self.assertEqual(errors, [])
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(summary["runs"], len(fixture_manifest["runs"]))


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

    def _temp_dataset(self, taxonomy=None, add_runs=None, manifest_patch=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name) / "data"
        shutil.copytree(DATA, base)
        if taxonomy is not None:
            (base / "categories.json").write_text(
                json.dumps(taxonomy, indent=2), encoding="utf-8"
            )
        manifest = copy.deepcopy(self.manifest)
        manifest["taxonomy"] = "data/categories.json"
        if add_runs:
            for rel, run in add_runs:
                (base / Path(rel).name).write_text(
                    json.dumps(run, indent=2), encoding="utf-8"
                )
                manifest["runs"].append(rel)
        if manifest_patch:
            manifest_patch(manifest)
        (base / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        return base, base / "categories.json"

    def test_qualification_gate_mutations(self):
        base = make_run(self.taxonomy)
        self.assertEqual(
            VALIDATOR.validate_run(base, self.taxonomy, self.limits), []
        )

        run = copy.deepcopy(base)
        run["not_a_grant"] = True
        errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
        self.assertTrue(any("not_a_grant" in error for error in errors), errors)

        run = copy.deepcopy(base)
        run["legacy_pre_grant_rule"] = True
        errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
        self.assertTrue(
            any("legacy_pre_grant_rule" in error for error in errors), errors
        )

        run = copy.deepcopy(base)
        run["standard_metrics"]["subscription_granted"] = False
        errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
        self.assertTrue(
            any("platform" in error or "qualify" in error for error in errors),
            errors,
        )

        for granted in (True, False):
            run = copy.deepcopy(base)
            run["standard_metrics"]["subscription_granted"] = granted
            run["standard_metrics"]["subscription_grant_source"] = "gifted"
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(any("gifted" in error for error in errors), errors)
            run["legacy_pre_grant_rule"] = True
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(any("gifted" in error for error in errors), errors)
            self.assertTrue(
                any("legacy_pre_grant_rule" in error for error in errors), errors
            )

        self_paid = make_run(
            self.taxonomy,
            cost_basis="prepaid-subscription-fee",
            budget_usd=50,
            granted=False,
            source="self-paid",
            legacy_pre=True,
        )
        self.assertEqual(
            VALIDATOR.validate_run(self_paid, self.taxonomy, self.limits), []
        )

        none_free = make_run(
            self.taxonomy,
            cost_basis="free-tier",
            budget_usd=0,
            granted=False,
            source="none",
            legacy_pre=True,
        )
        self.assertEqual(
            VALIDATOR.validate_run(none_free, self.taxonomy, self.limits), []
        )

        missing_flag = make_run(
            self.taxonomy,
            granted=False,
            source="self-paid",
            legacy_pre=False,
        )
        errors = VALIDATOR.validate_run(missing_flag, self.taxonomy, self.limits)
        self.assertTrue(
            any("legacy_pre_grant_rule" in error for error in errors), errors
        )

        granted_legacy = make_run(
            self.taxonomy,
            granted=True,
            source="self-paid",
            legacy_pre=True,
        )
        errors = VALIDATOR.validate_run(granted_legacy, self.taxonomy, self.limits)
        self.assertTrue(
            any("subscription_granted false" in error for error in errors), errors
        )

        platform_legacy = copy.deepcopy(base)
        platform_legacy["legacy_pre_grant_rule"] = True
        errors = VALIDATOR.validate_run(platform_legacy, self.taxonomy, self.limits)
        self.assertTrue(
            any("legacy_pre_grant_rule" in error for error in errors), errors
        )

        bogus = copy.deepcopy(base)
        bogus["standard_metrics"]["subscription_grant_source"] = "bogus"
        errors = VALIDATOR.validate_run(bogus, self.taxonomy, self.limits)
        self.assertTrue(errors)

    def test_dataset_accepts_legacy_and_platform_runs(self):
        legacy = make_run(
            self.taxonomy,
            run_id="synthetic-legacy-run",
            budget_usd=50,
            granted=False,
            source="self-paid",
            legacy_pre=True,
        )
        platform = make_run(
            self.taxonomy,
            run_id="synthetic-platform-run",
            budget_usd=50,
            granted=True,
            source="platform",
        )
        base, taxonomy_path = self._temp_dataset(
            add_runs=[
                ("data/run-synthetic-legacy.json", legacy),
                ("data/run-synthetic-platform.json", platform),
            ]
        )
        errors, summary = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertEqual(errors, [])
        self.assertEqual(summary["errors"], 0)

    def test_budget_semantics_mutations(self):
        prepaid = make_run(
            self.taxonomy, cost_basis="prepaid-subscription-fee", budget_usd=50
        )
        self.assertEqual(
            VALIDATOR.validate_run(prepaid, self.taxonomy, self.limits), []
        )
        for bad in (0, None, -5):
            run = copy.deepcopy(prepaid)
            run["budget_usd"] = bad
            run["standard_metrics"]["budget_usd"] = bad
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(
                any("budget_usd" in error for error in errors), (bad, errors)
            )

        api = make_run(self.taxonomy, cost_basis="usd-api-cap", budget_usd=200)
        self.assertEqual(
            VALIDATOR.validate_run(api, self.taxonomy, self.limits), []
        )
        for bad in (0, None, -1):
            run = copy.deepcopy(api)
            run["budget_usd"] = bad
            run["standard_metrics"]["budget_usd"] = bad
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(
                any("budget_usd" in error for error in errors), (bad, errors)
            )

        free = make_run(self.taxonomy, cost_basis="free-tier", budget_usd=0)
        self.assertEqual(
            VALIDATOR.validate_run(free, self.taxonomy, self.limits), []
        )
        for bad in (1, 5, None):
            run = copy.deepcopy(free)
            run["budget_usd"] = bad
            run["standard_metrics"]["budget_usd"] = bad
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(
                any(
                    "free-tier" in error or "budget_usd" in error
                    for error in errors
                ),
                (bad, errors),
            )

        unknown = make_run(
            self.taxonomy,
            cost_basis="paid-plan-price-unknown",
            budget_usd=None,
        )
        self.assertEqual(
            VALIDATOR.validate_run(unknown, self.taxonomy, self.limits), []
        )
        for bad in (0, 10):
            run = copy.deepcopy(unknown)
            run["budget_usd"] = bad
            run["standard_metrics"]["budget_usd"] = bad
            errors = VALIDATOR.validate_run(run, self.taxonomy, self.limits)
            self.assertTrue(
                any(
                    "paid-plan-price-unknown" in error or "budget_usd" in error
                    for error in errors
                ),
                (bad, errors),
            )

    def test_api_ceiling_and_legacy_flag_mutations(self):
        self.assertEqual(
            VALIDATOR.validate_manifest(self.manifest, DATA, TAXONOMY_PATH)[0], []
        )
        for bad in (201, 999, 0, -1, True, None):
            manifest = copy.deepcopy(self.manifest)
            manifest["limits"]["api_run_ceiling_usd"] = bad
            errors, _ = VALIDATOR.validate_manifest(
                manifest, DATA, TAXONOMY_PATH
            )
            self.assertTrue(
                any("api_run_ceiling_usd" in error for error in errors),
                (bad, errors),
            )
        exact_float = copy.deepcopy(self.manifest)
        exact_float["limits"]["api_run_ceiling_usd"] = 200.0
        self.assertEqual(
            VALIDATOR.validate_manifest(exact_float, DATA, TAXONOMY_PATH)[0], []
        )

        limits = {"api_run_ceiling_usd": API_CEILING}
        api = make_run(self.taxonomy, cost_basis="usd-api-cap", budget_usd=200)
        self.assertEqual(
            VALIDATOR.validate_run(api, self.taxonomy, limits), []
        )
        for budget in (201, 999):
            over = make_run(
                self.taxonomy, cost_basis="usd-api-cap", budget_usd=budget
            )
            errors = VALIDATOR.validate_run(over, self.taxonomy, limits)
            self.assertTrue(
                any("ceiling" in error for error in errors), (budget, errors)
            )
            over_legacy = make_run(
                self.taxonomy,
                cost_basis="usd-api-cap",
                budget_usd=budget,
                legacy_over=True,
            )
            self.assertEqual(
                VALIDATOR.validate_run(over_legacy, self.taxonomy, limits), []
            )

        in_ceiling_flag = make_run(
            self.taxonomy,
            cost_basis="usd-api-cap",
            budget_usd=200,
            legacy_over=True,
        )
        errors = VALIDATOR.validate_run(in_ceiling_flag, self.taxonomy, limits)
        self.assertTrue(
            any("legacy_over_ceiling" in error for error in errors), errors
        )

        non_api_flag = make_run(
            self.taxonomy,
            cost_basis="prepaid-subscription-fee",
            budget_usd=50,
            legacy_over=True,
        )
        errors = VALIDATOR.validate_run(non_api_flag, self.taxonomy, limits)
        self.assertTrue(
            any("legacy_over_ceiling" in error for error in errors), errors
        )

        null_api_flag = make_run(
            self.taxonomy,
            cost_basis="usd-api-cap",
            budget_usd=None,
            legacy_over=True,
        )
        errors = VALIDATOR.validate_run(null_api_flag, self.taxonomy, limits)
        self.assertTrue(
            any(
                "legacy_over_ceiling" in error or "budget_usd" in error
                for error in errors
            ),
            errors,
        )

    def test_manifest_validation_mutations(self):
        self.assertEqual(
            VALIDATOR.validate_manifest(self.manifest, DATA, TAXONOMY_PATH)[0], []
        )
        missing_taxonomy = copy.deepcopy(self.manifest)
        missing_taxonomy.pop("taxonomy", None)
        errors, _ = VALIDATOR.validate_manifest(
            missing_taxonomy, DATA, TAXONOMY_PATH
        )
        self.assertTrue(any("taxonomy" in error for error in errors), errors)

        wrong_taxonomy = copy.deepcopy(self.manifest)
        wrong_taxonomy["taxonomy"] = "data/run-200usd.json"
        errors, _ = VALIDATOR.validate_manifest(
            wrong_taxonomy, DATA, TAXONOMY_PATH
        )
        self.assertTrue(any("taxonomy" in error for error in errors), errors)

        missing_rules = copy.deepcopy(self.manifest)
        missing_rules.pop("rules", None)
        errors, _ = VALIDATOR.validate_manifest(
            missing_rules, DATA, TAXONOMY_PATH
        )
        self.assertTrue(any("qualification" in error for error in errors), errors)

        missing_limits = copy.deepcopy(self.manifest)
        missing_limits.pop("limits", None)
        errors, _ = VALIDATOR.validate_manifest(
            missing_limits, DATA, TAXONOMY_PATH
        )
        self.assertTrue(any("limits" in error for error in errors), errors)

        bad_basis = copy.deepcopy(self.manifest)
        bad_basis["limits"]["api_run_ceiling_basis"] = ""
        errors, _ = VALIDATOR.validate_manifest(
            bad_basis, DATA, TAXONOMY_PATH
        )
        self.assertTrue(
            any("api_run_ceiling_basis" in error for error in errors), errors
        )

        missing_run = copy.deepcopy(self.manifest)
        missing_run["runs"].append("data/run-does-not-exist.json")
        errors, _ = VALIDATOR.validate_manifest(
            missing_run, DATA, TAXONOMY_PATH
        )
        self.assertTrue(any("does not resolve" in error for error in errors), errors)

        for field in ("featured_run_id", "live_strip_run_id"):
            bad_id = copy.deepcopy(self.manifest)
            bad_id[field] = "no-such-run-id"
            errors, _ = VALIDATOR.validate_manifest(
                bad_id, DATA, TAXONOMY_PATH
            )
            self.assertTrue(any(field in error for error in errors), errors)

            empty_id = copy.deepcopy(self.manifest)
            empty_id[field] = ""
            errors, _ = VALIDATOR.validate_manifest(
                empty_id, DATA, TAXONOMY_PATH
            )
            self.assertTrue(any(field in error for error in errors), errors)

            missing_id = copy.deepcopy(self.manifest)
            missing_id.pop(field, None)
            errors, _ = VALIDATOR.validate_manifest(
                missing_id, DATA, TAXONOMY_PATH
            )
            self.assertTrue(any(field in error for error in errors), errors)

    def test_qualification_mismatch_and_weak_text_mutations(self):
        mismatch = copy.deepcopy(self.manifest)
        mismatch["rules"]["qualification"] = (
            "A run qualifies only when its subscription was granted by the "
            "platform itself — not gifted or shared."
        )
        errors, _ = VALIDATOR.validate_manifest(
            mismatch, DATA, TAXONOMY_PATH
        )
        self.assertTrue(
            any("match taxonomy qualification" in error for error in errors),
            errors,
        )

        weak = "Runs qualify when fair."
        weak_taxonomy = copy.deepcopy(self.taxonomy)
        weak_taxonomy["qualification"] = weak
        errors = VALIDATOR.validate_taxonomy(weak_taxonomy)
        self.assertTrue(
            any("platform" in error or "gift" in error for error in errors),
            errors,
        )
        weak_manifest = copy.deepcopy(self.manifest)
        weak_manifest["rules"]["qualification"] = weak
        errors, _ = VALIDATOR.validate_manifest(
            weak_manifest, DATA, TAXONOMY_PATH, weak_taxonomy
        )
        self.assertTrue(
            any("platform" in error or "gift" in error for error in errors),
            errors,
        )

        whitespace = copy.deepcopy(self.manifest)
        qualification = self.taxonomy["qualification"]
        whitespace["rules"]["qualification"] = (
            "  " + qualification.replace(" ", "\n  ") + "  "
        )
        errors, _ = VALIDATOR.validate_manifest(
            whitespace, DATA, TAXONOMY_PATH
        )
        self.assertEqual(errors, [])

    def test_dynamic_category_addition_via_cli(self):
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
        synthetic = make_run(
            taxonomy,
            run_id="synthetic-experiment-run",
            category="experiment",
            variant="controlled-run",
            provider="*",
            granted=True,
            source="platform",
        )
        self.assertEqual(
            VALIDATOR.validate_run(synthetic, taxonomy, self.limits), []
        )

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            shutil.copytree(DATA, base)
            (base / "categories.json").write_text(
                json.dumps(taxonomy, indent=2), encoding="utf-8"
            )
            manifest = copy.deepcopy(self.manifest)
            manifest["taxonomy"] = "data/categories.json"
            run_rel = "data/run-synthetic-experiment.json"
            (base / Path(run_rel).name).write_text(
                json.dumps(synthetic, indent=2), encoding="utf-8"
            )
            manifest["runs"].append(run_rel)
            run_ids = {run["id"] for run in self.runs}
            self.assertIn(manifest["featured_run_id"], run_ids)
            self.assertIn(manifest["live_strip_run_id"], run_ids)
            (base / "manifest.json").write_text(
                json.dumps(manifest, indent=2), encoding="utf-8"
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--base",
                    str(base),
                    "--taxonomy",
                    str(base / "categories.json"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["errors"], [])
            self.assertEqual(payload["summary"]["runs"], len(manifest["runs"]))

    def test_proposed_and_deprecated_lifecycle_mutations(self):
        cat = None
        for candidate, meta in self.taxonomy["categories"].items():
            if meta.get("status") != "active":
                continue
            active_variants = [
                v
                for v, vmeta in meta.get("variants", {}).items()
                if vmeta.get("status") == "active"
            ]
            if len(active_variants) >= 2:
                cat = candidate
                break
        self.assertIsNotNone(cat, "need an active category with >=2 active variants")
        run = next(run for run in self.runs if run.get("category") == cat)

        proposed_taxonomy = copy.deepcopy(self.taxonomy)
        proposed_taxonomy["categories"][cat]["status"] = "proposed"
        self.assertEqual(VALIDATOR.validate_taxonomy(proposed_taxonomy), [])
        errors = VALIDATOR.validate_run(run, proposed_taxonomy, self.limits)
        self.assertTrue(
            any("active category" in error for error in errors), errors
        )
        base, taxonomy_path = self._temp_dataset(taxonomy=proposed_taxonomy)
        errors, _ = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertTrue(
            any("proposed category" in error for error in errors), errors
        )

        deprecated_taxonomy = copy.deepcopy(self.taxonomy)
        deprecated_meta = deprecated_taxonomy["categories"][cat]
        deprecated_meta["status"] = "deprecated"
        deprecated_meta["deprecated_at"] = "2026-12-16"
        deprecated_meta["deprecation_reason"] = "Archived category."
        self.assertEqual(VALIDATOR.validate_taxonomy(deprecated_taxonomy), [])
        errors = VALIDATOR.validate_run(run, deprecated_taxonomy, self.limits)
        self.assertTrue(
            any("active category" in error for error in errors), errors
        )
        base, taxonomy_path = self._temp_dataset(taxonomy=deprecated_taxonomy)
        errors, _ = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertTrue(
            any("deprecated category" in error for error in errors), errors
        )

        no_active_variant = copy.deepcopy(self.taxonomy)
        for vmeta in no_active_variant["categories"][cat]["variants"].values():
            vmeta["status"] = "proposed"
        self.assertEqual(VALIDATOR.validate_taxonomy(no_active_variant), [])
        base, taxonomy_path = self._temp_dataset(taxonomy=no_active_variant)
        errors, _ = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertTrue(
            any(
                "active category" in error and "active variant" in error
                for error in errors
            ),
            errors,
        )
        empty_new = copy.deepcopy(self.taxonomy)
        empty_new["categories"]["planned-category"] = {
            "label": "Planned category",
            "description": "New category awaiting its first variant.",
            "order": 999,
            "status": "proposed",
            "aliases": [],
            "variants": {},
        }
        self.assertEqual(VALIDATOR.validate_taxonomy(empty_new), [])

        proposed_variant_taxonomy = copy.deepcopy(self.taxonomy)
        variants = proposed_variant_taxonomy["categories"][cat]["variants"]
        variants["proposed-mode"] = {
            "label": "Proposed mode",
            "description": "Planned variant with no runs yet.",
            "order": 999,
            "status": "proposed",
            "aliases": [],
        }
        self.assertEqual(
            VALIDATOR.validate_taxonomy(proposed_variant_taxonomy), []
        )
        proposed_run = copy.deepcopy(run)
        proposed_run["category_variant"] = "proposed-mode"
        errors = VALIDATOR.validate_run(
            proposed_run, proposed_variant_taxonomy, self.limits
        )
        self.assertTrue(any("proposed" in error for error in errors), errors)
        base, taxonomy_path = self._temp_dataset(
            taxonomy=proposed_variant_taxonomy
        )
        errors, _ = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertEqual(errors, [])

        deprecated_variant_taxonomy = copy.deepcopy(self.taxonomy)
        variants = deprecated_variant_taxonomy["categories"][cat]["variants"]
        variant = run["category_variant"]
        vmeta = variants[variant]
        vmeta["status"] = "deprecated"
        vmeta["deprecated_at"] = "2026-12-16"
        vmeta["deprecation_reason"] = "Retired variant."
        self.assertEqual(
            VALIDATOR.validate_taxonomy(deprecated_variant_taxonomy), []
        )
        errors = VALIDATOR.validate_run(
            run, deprecated_variant_taxonomy, self.limits
        )
        self.assertTrue(
            any("active variant" in error for error in errors), errors
        )
        base, taxonomy_path = self._temp_dataset(
            taxonomy=deprecated_variant_taxonomy
        )
        errors, _ = VALIDATOR.validate_dataset(base, taxonomy_path)
        self.assertTrue(
            any("deprecated variant" in error for error in errors), errors
        )

    def test_deprecated_lifecycle_metadata_and_replaced_by(self):
        taxonomy = copy.deepcopy(self.taxonomy)
        cat, variant = next(
            (c, v)
            for c, meta in taxonomy["categories"].items()
            for v in meta["variants"]
        )
        variants = taxonomy["categories"][cat]["variants"]
        variants["replacement-burn"] = {
            "label": "Replacement burn",
            "description": "Active replacement variant.",
            "order": 999,
            "status": "active",
            "aliases": [],
        }
        vmeta = variants[variant]
        vmeta["status"] = "deprecated"
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(
            any("deprecated_at" in error for error in errors), errors
        )
        self.assertTrue(
            any("deprecation_reason" in error for error in errors), errors
        )
        vmeta["deprecated_at"] = "2026-12-16"
        vmeta["deprecation_reason"] = "Replaced by a newer variant."
        self.assertEqual(VALIDATOR.validate_taxonomy(taxonomy), [])
        vmeta["replaced_by"] = "replacement-burn"
        self.assertEqual(VALIDATOR.validate_taxonomy(taxonomy), [])
        vmeta["replaced_by"] = "not-a-sibling"
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("replaced_by" in error for error in errors), errors)
        vmeta["replaced_by"] = variant
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("replaced_by" in error for error in errors), errors)
        vmeta["replaced_by"] = "replacement-burn"

        active_with_deprecation = copy.deepcopy(self.taxonomy)
        first_cat = next(iter(active_with_deprecation["categories"]))
        first_variant = next(
            iter(active_with_deprecation["categories"][first_cat]["variants"])
        )
        active_with_deprecation["categories"][first_cat]["variants"][
            first_variant
        ]["deprecated_at"] = "2026-12-16"
        errors = VALIDATOR.validate_taxonomy(active_with_deprecation)
        self.assertTrue(
            any("deprecated_at" in error for error in errors), errors
        )

        category_deprecation = copy.deepcopy(self.taxonomy)
        category_deprecation["categories"][first_cat]["deprecation_reason"] = "Old"
        errors = VALIDATOR.validate_taxonomy(category_deprecation)
        self.assertTrue(
            any("deprecation_reason" in error for error in errors), errors
        )

    def test_duplicate_slug_and_alias_rejected(self):
        cats = list(self.taxonomy["categories"])
        cat1, cat2 = cats[0], cats[1]
        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"][cat1]["aliases"] = [cat2]
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("duplicate" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        first_variant = next(iter(taxonomy["categories"][cat1]["variants"]))
        taxonomy["categories"][cat1]["variants"][first_variant]["aliases"] = [cat2]
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("duplicate" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"][cat2]["variants"][first_variant] = {
            "label": "Duplicate",
            "description": "Duplicate variant slug across categories.",
            "order": 999,
            "status": "active",
            "aliases": [],
        }
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("duplicate" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"][cat1]["variants"]["Bad_Slug"] = {
            "label": "Bad",
            "description": "Invalid slug.",
            "order": 999,
            "status": "active",
            "aliases": [],
        }
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(any("slug" in error for error in errors), errors)

        taxonomy = copy.deepcopy(self.taxonomy)
        taxonomy["categories"][cat1]["aliases"] = ["Not A Slug"]
        errors = VALIDATOR.validate_taxonomy(taxonomy)
        self.assertTrue(
            any("alias" in error or "slug" in error for error in errors), errors
        )

    def test_provider_brand_lint_compound_labels(self):
        self.assertEqual(
            VALIDATOR.provider_vocabulary_errors(self.taxonomy, self.runs), []
        )
        first_cat = next(iter(self.taxonomy["categories"]))
        for brand in ("Grokbot", "CursorAI", "OpenAIish", "KimiCode"):
            taxonomy = copy.deepcopy(self.taxonomy)
            taxonomy["categories"][first_cat]["description"] = (
                f"A run for {brand} users."
            )
            errors = VALIDATOR.provider_vocabulary_errors(taxonomy, self.runs)
            self.assertTrue(errors, brand)

            run = make_run(self.taxonomy)
            run["standard_metrics"]["parallelization"] = f"{brand} swarm"
            errors = VALIDATOR.provider_vocabulary_errors(self.taxonomy, [run])
            self.assertTrue(errors, brand)

        clean = copy.deepcopy(self.taxonomy)
        clean["categories"][first_cat]["description"] = (
            "Natural laws of parallel work."
        )
        self.assertEqual(
            VALIDATOR.provider_vocabulary_errors(clean, self.runs), []
        )
        bad_short = copy.deepcopy(self.taxonomy)
        bad_short["categories"][first_cat]["description"] = "Runs on aws cloud."
        self.assertTrue(
            VALIDATOR.provider_vocabulary_errors(bad_short, self.runs)
        )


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


class _DumpedDomParser(HTMLParser):
    TARGET_CONTAINERS = {
        "board-category-chips",
        "board-variant-chips",
        "taxonomy",
        "taxonomy-body",
    }
    CHIP_CONTAINERS = {"board-category-chips", "board-variant-chips"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids: dict[str, dict[str, str | None]] = {}
        self.board_headers: list[str] = []
        self.rows: list[dict] = []
        self.category_chips: list[dict] = []
        self.variant_chips: list[dict] = []
        self.taxonomy_text: list[str] = []
        self._open_containers: list[tuple[str, str]] = []
        self._in_board_table = False
        self._in_thead = False
        self._in_th = False
        self._th_text: list[str] = []
        self._current_row = None

    def _current_container(self):
        return self._open_containers[-1][1] if self._open_containers else None

    def handle_starttag(self, tag, attrs):
        attrs_map = dict(attrs)
        elem_id = attrs_map.get("id")
        if elem_id:
            self.ids.setdefault(elem_id, attrs_map)
        if elem_id in self.TARGET_CONTAINERS:
            self._open_containers.append((tag, elem_id))
        if tag == "table" and "board" in (attrs_map.get("class") or "").split():
            self._in_board_table = True
        elif tag == "thead" and self._in_board_table:
            self._in_thead = True
        elif tag == "th" and self._in_thead:
            self._in_th = True
            self._th_text = []
        elif (
            tag == "tr"
            and self._in_board_table
            and "data-run-id" in attrs_map
        ):
            self._current_row = {
                "attrs": attrs_map,
                "cells": 0,
                "hidden": "hidden" in attrs_map,
            }
            self.rows.append(self._current_row)
        elif tag == "td" and self._current_row is not None:
            self._current_row["cells"] += 1
        elif tag == "button":
            container = self._current_container()
            if container == "board-category-chips":
                self.category_chips.append(attrs_map)
            elif container == "board-variant-chips":
                self.variant_chips.append(attrs_map)

    def handle_endtag(self, tag):
        if tag == "th" and self._in_th:
            self._in_th = False
            text = re.sub(r"\s+", " ", "".join(self._th_text)).strip()
            self.board_headers.append(text)
        elif tag == "thead" and self._in_thead:
            self._in_thead = False
        elif tag == "tr" and self._current_row is not None:
            self._current_row = None
        elif tag == "table" and self._in_board_table:
            self._in_board_table = False
        if self._open_containers and self._open_containers[-1][0] == tag:
            self._open_containers.pop()

    def handle_data(self, data):
        if self._in_th:
            self._th_text.append(data)
        if self._current_container() in {"taxonomy", "taxonomy-body"}:
            self.taxonomy_text.append(data)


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
        "burst-swarm": {
          label: "Burst swarm",
          description: "Burst swarm variant.",
          order: 10,
          status: "active",
          aliases: ["burst"],
        },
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
        "empty-fleet": {
          label: "Empty fleet",
          description: "Active variant with zero runs.",
          order: 30,
          status: "active",
          aliases: [],
        },
        "retired-fleet": {
          label: "Retired fleet",
          description: "Deprecated variant.",
          order: 40,
          status: "deprecated",
          aliases: ["old-fleet"],
          deprecated_at: "2026-12-16",
          deprecation_reason: "Retired variant.",
        },
      },
    },
    retired: {
      label: "Retired",
      description: "Deprecated category.",
      order: 90,
      status: "deprecated",
      aliases: ["old"],
      deprecated_at: "2026-12-16",
      deprecation_reason: "Retired category.",
      variants: {
        "old-variant": {
          label: "Old variant",
          description: "Old variant.",
          order: 10,
          status: "active",
          aliases: [],
        },
      },
    },
    upcoming: {
      label: "Upcoming",
      description: "Proposed category.",
      order: 95,
      status: "proposed",
      aliases: [],
      variants: {
        planned: {
          label: "Planned",
          description: "Planned variant.",
          order: 10,
          status: "proposed",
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
assert.equal(board.formatBudgetCell(freeRun).trim(), "$0 · free tier");
assert.equal(board.formatClockCell(freeRun).trim(), "—");
assert.equal(board.formatParallelCell(freeRun).trim(), "—");
assert.equal(board.formatMeterCell(freeRun).trim(), "free quota");
assert.equal(board.formatValueCell(freeRun).trim(), "—");

const prepaidRun = makeRun({ budget_usd: 99 }, { budget_usd: 99 });
assert.equal(board.formatBudgetCell(prepaidRun).trim(), "$99 · prepaid sub");

const apiCapRun = makeRun(
  {
    cost_basis: "usd-api-cap",
    budget_usd: 200,
    meter_kind: "api-budget",
    meter_used_percent: 0,
  },
  { budget_usd: 200 }
);
assert.equal(board.formatBudgetCell(apiCapRun).trim(), "$200 · API cap");
assert.equal(board.formatMeterCell(apiCapRun).trim(), "API budget · 0%");
assert.equal(board.formatParallelCell(apiCapRun).trim(), "8 L1 seats");

const legacyRun = makeRun(
  {
    cost_basis: "usd-api-cap",
    budget_usd: 300,
    meter_kind: "api-budget",
    meter_used_percent: 0,
  },
  { budget_usd: 300, legacy_over_ceiling: true }
);
assert.equal(
  board.formatBudgetCell(legacyRun).trim(),
  "$300 · API cap · over ceiling (legacy)"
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
assert.equal(
  board.formatBudgetCell(unknownPaidRun).trim(),
  "paid plan · price n/a"
);
assert.equal(board.formatMeterCell(unknownPaidRun).trim(), "—");
assert.equal(board.formatClockCell(unknownPaidRun).trim(), "—");
assert.equal(board.formatValueCell(unknownPaidRun).trim(), "—");

const measuredRun = makeRun({
  value_usd: 1515,
  value_kind: "measured-savings",
});
const measuredCell = board.formatValueCell(measuredRun);
assert.ok(measuredCell.includes("measured") && /1,?515/.test(measuredCell), measuredCell);
const extrapolatedRun = makeRun({
  value_usd: 4519,
  value_kind: "extrapolated-savings",
});
assert.ok(board.formatValueCell(extrapolatedRun).includes("projected"));
const expectedRun = makeRun({
  value_usd: 5000,
  value_kind: "expected-claim",
});
assert.ok(board.formatValueCell(expectedRun).includes("expected claim"));
const zeroValueRun = makeRun({
  value_usd: 0,
  value_kind: "measured-savings",
});
const zeroCell = board.formatValueCell(zeroValueRun);
assert.ok(zeroCell.includes("$0") && zeroCell.includes("measured"), zeroCell);

const cursorRun = makeRun({});
assert.equal(board.formatClockCell(cursorRun).trim(), "26.09h · measured close");
assert.equal(board.formatMeterCell(cursorRun).trim(), "monthly included · 79%");

const seedRun = makeRun({
  wall_clock_hours: 48,
  clock_basis: "self-reported-estimate",
});
assert.equal(board.formatClockCell(seedRun).trim(), "48h · self-reported");

assert.equal(board.categoryLabel(taxonomy, "fleet"), "Fleet");
assert.equal(
  board.variantLabel(taxonomy, "fleet", "quota-fleet"),
  "Quota fleet"
);

const quotaRun = makeRun(
  {},
  { id: "quota-1", category: "fleet", category_variant: "quota-fleet" }
);
const quotaRun2 = makeRun(
  {},
  { id: "quota-2", category: "fleet", category_variant: "quota-fleet" }
);
const budgetRun = makeRun(
  {},
  { id: "budget-1", category: "fleet", category_variant: "budget-fleet" }
);
const goalRun = makeRun(
  {},
  { id: "goal-1", category: "oneshot", category_variant: "goal-swarm" }
);
const retiredRun = makeRun(
  {},
  { id: "old-1", category: "retired", category_variant: "old-variant" }
);
const runs = [quotaRun, quotaRun2, budgetRun, goalRun, retiredRun];

const filters = board.boardFilters(taxonomy, runs);
assert.deepEqual(filters.categories, [
  { slug: "oneshot", label: "Oneshot", count: 1 },
  { slug: "fleet", label: "Fleet", count: 3 },
]);
assert.deepEqual(
  filters.variants.map((v) => [v.category, v.slug, v.count]),
  [
    ["oneshot", "burst-swarm", 0],
    ["oneshot", "goal-swarm", 1],
    ["fleet", "quota-fleet", 2],
    ["fleet", "budget-fleet", 1],
    ["fleet", "empty-fleet", 0],
  ]
);

assert.equal(board.matchRun(quotaRun, {}), true);
assert.equal(board.matchRun(quotaRun, { category: "", variant: "" }), true);
assert.equal(board.matchRun(quotaRun, { category: "fleet" }), true);
assert.equal(board.matchRun(goalRun, { category: "fleet" }), false);
assert.equal(
  board.matchRun(quotaRun, { category: "fleet", variant: "quota-fleet" }),
  true
);
assert.equal(
  board.matchRun(quotaRun, { category: "fleet", variant: "budget-fleet" }),
  false
);

assert.deepEqual(
  board.parseBoardHash("#board?category=fleet&variant=quota-fleet", taxonomy),
  { category: "fleet", variant: "quota-fleet" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=fleets&variant=quota", taxonomy),
  { category: "fleet", variant: "quota-fleet" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=bogus&variant=also-bogus", taxonomy),
  { category: "", variant: "" }
);
assert.deepEqual(board.parseBoardHash("#thesis", taxonomy), {
  category: "",
  variant: "",
});
assert.deepEqual(
  board.parseBoardHash("#board?category=old&variant=old-variant", taxonomy),
  { category: "", variant: "" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=fleet&variant=retired-fleet", taxonomy),
  { category: "fleet", variant: "" }
);

assert.equal(
  board.serializeBoardHash({ category: "fleet", variant: "quota-fleet" }),
  "#board?category=fleet&variant=quota-fleet"
);
assert.equal(board.serializeBoardHash({}), "#board");
assert.equal(board.serializeBoardHash({ category: "", variant: "" }), "#board");
const roundtrip = board.parseBoardHash(
  board.serializeBoardHash({ category: "fleet", variant: "quota-fleet" }),
  taxonomy
);
assert.deepEqual(roundtrip, { category: "fleet", variant: "quota-fleet" });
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
        self.assertEqual(self.parser.board_headers, BOARD_HEADERS)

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


class _QuietHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def _serve_repo():
    handler = functools.partial(_QuietHTTPRequestHandler, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _chromium_dump(url: str) -> str:
    proc = subprocess.run(
        [
            CHROMIUM,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--virtual-time-budget=4000",
            "--dump-dom",
            url,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"chromium --dump-dom failed ({proc.returncode}):\n{proc.stderr}"
        )
    return proc.stdout


@unittest.skipUnless(CHROMIUM, "headless chromium/chrome binary not found")
class ChromiumDomSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json(MANIFEST_PATH)
        cls.taxonomy = load_json(TAXONOMY_PATH)
        cls.runs = [
            load_json(resolve_dataset_path(DATA, rel))
            for rel in cls.manifest["runs"]
        ]
        cls.runs_by_id = {run["id"]: run for run in cls.runs}
        cls.server, cls.thread = _serve_repo()
        cls.base_url = (
            f"http://127.0.0.1:{cls.server.server_address[1]}"
            "/speedrun/index.html"
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def _parse_dom(self, url: str) -> _DumpedDomParser:
        parser = _DumpedDomParser()
        parser.feed(_chromium_dump(url))
        parser.close()
        return parser

    def test_board_dom_rendering_and_deep_link(self):
        parser = self._parse_dom(self.base_url)
        self.assertEqual(parser.board_headers, BOARD_HEADERS)
        self.assertEqual(len(parser.rows), len(self.runs))
        for row in parser.rows:
            self.assertEqual(row["cells"], 11, row)
        row_ids = {row["attrs"].get("data-run-id") for row in parser.rows}
        self.assertEqual(row_ids, set(self.runs_by_id))
        for row in parser.rows:
            attrs = row["attrs"]
            self.assertIn("data-qualification", attrs)
            qualification = attrs.get("data-qualification")
            self.assertIn(qualification, {"platform-granted", "legacy-pre-grant"})
            run = self.runs_by_id[attrs["data-run-id"]]
            expected = (
                "legacy-pre-grant"
                if run.get("legacy_pre_grant_rule") is True
                else "platform-granted"
            )
            self.assertEqual(qualification, expected, run["id"])
            self.assertIn("data-category", attrs)
            self.assertIn("data-variant", attrs)
            self.assertIn("data-status", attrs)

        active_categories = {
            slug
            for slug, meta in self.taxonomy["categories"].items()
            if meta.get("status") == "active"
        }
        active_variants = {
            vslug
            for meta in self.taxonomy["categories"].values()
            if meta.get("status") == "active"
            for vslug, vmeta in meta.get("variants", {}).items()
            if vmeta.get("status") == "active"
        }
        self.assertTrue(parser.category_chips)
        self.assertTrue(parser.variant_chips)
        self.assertEqual(
            {chip.get("data-category") for chip in parser.category_chips},
            active_categories | {""},
        )
        self.assertEqual(
            {chip.get("data-variant") for chip in parser.variant_chips},
            active_variants | {""},
        )
        for chip in parser.category_chips + parser.variant_chips:
            self.assertIn("aria-pressed", chip)
            self.assertIn(chip.get("aria-pressed"), {"true", "false"})

        taxonomy_text = normalize_ws(" ".join(parser.taxonomy_text))
        qualification = normalize_ws(str(self.taxonomy.get("qualification") or ""))
        self.assertTrue(qualification)
        self.assertIn(qualification, taxonomy_text)
        lower_taxonomy = taxonomy_text.lower()
        self.assertIn("legacy", lower_taxonomy)
        self.assertTrue(
            "reference" in lower_taxonomy or "pre-rule" in lower_taxonomy,
            taxonomy_text,
        )

        deep_parser = self._parse_dom(
            self.base_url + "#board?category=fleet&variant=quota-fleet"
        )
        self.assertEqual(len(deep_parser.rows), len(self.runs))
        expected_visible = {
            run["id"]
            for run in self.runs
            if run.get("category") == "fleet"
            and run.get("category_variant") == "quota-fleet"
        }
        self.assertTrue(expected_visible)
        visible = {
            row["attrs"]["data-run-id"]
            for row in deep_parser.rows
            if not row["hidden"]
        }
        hidden = {
            row["attrs"]["data-run-id"]
            for row in deep_parser.rows
            if row["hidden"]
        }
        self.assertEqual(visible, expected_visible)
        self.assertEqual(hidden, set(self.runs_by_id) - expected_visible)


class DocsCiTests(unittest.TestCase):
    def test_readme_documents_standard_metrics_and_workflow(self):
        text = README.read_text(encoding="utf-8")
        lower = text.lower()
        self.assertNotIn("Eight runs", text)
        self.assertTrue(
            "standard_metrics" in text or "standard metrics" in lower
        )
        self.assertIn("category", lower)
        self.assertIn("variant", lower)
        self.assertIn("platform", lower)
        self.assertIn("gift", lower)
        self.assertIn("legacy_pre_grant_rule", text)
        self.assertIn("self-paid", text)
        self.assertIn("none", lower)
        self.assertIn("api_run_ceiling_usd", text)
        self.assertIn("$200", text)
        self.assertIn("2026-12-16", text)
        self.assertIn("budget_usd", text)
        self.assertIn("free-tier", text)
        self.assertIn("paid-plan-price-unknown", text)
        self.assertIn("active", lower)
        self.assertIn("proposed", lower)
        self.assertIn("deprecated", lower)
        self.assertIn("provider", lower)
        self.assertIn("wildcard", lower)
        self.assertIn("validate_board.py", text)
        self.assertIn("tests.test_speedrun_board", text)
        self.assertIn("invariant", lower)
        self.assertIn("headless", lower)
        self.assertTrue("chromium" in lower or "dom" in lower)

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
        self.assertIn("legacy_pre_grant_rule", section)
        self.assertIn("self-paid", lower)
        self.assertIn("none", lower)
        self.assertIn("200", section)
        self.assertIn("active", lower)
        self.assertIn("proposed", lower)
        self.assertIn("deprecated", lower)
        self.assertIn("invariant", lower)
        self.assertTrue("headless" in lower or "dom" in lower)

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
