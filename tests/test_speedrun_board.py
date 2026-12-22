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
REPORT_JS = SPEEDRUN / "report.js"
REPORT_UI_JS = SPEEDRUN / "report-ui.js"
METRICS_GLOSSARY_JS = SPEEDRUN / "metrics-glossary.js"
INDEX_HTML = SPEEDRUN / "index.html"
README = SPEEDRUN / "README.md"
METRICS_DOC = SPEEDRUN / "docs" / "METRICS.md"
AXES_DOC = SPEEDRUN / "docs" / "AXES.md"
CHANGELOG = ROOT / "CHANGELOG.md"
PAGES_WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"
VALIDATE_WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"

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
STANDARD_FIELDS = set(STANDARD_FIELD_ORDER)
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
CANONICAL_QUALIFICATION = (
    "A run qualifies only when its subscription was granted by the platform "
    "itself — not gifted, borrowed, shared, or token-abused."
)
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


def provider_lint_tokens(runs) -> set[str]:
    derived: set[str] = set()
    for run in runs:
        provider = run.get("provider")
        if not isinstance(provider, str):
            continue
        for raw in re.split(r"[^a-z0-9]+", provider.lower()):
            if len(raw) >= 3 and raw not in PROVIDER_STOPWORDS:
                derived.add(raw)
    return derived | set(VALIDATOR.PROVIDER_BRAND_DENYLIST)


def qualification_tier_counts(runs) -> dict[str, int]:
    counts = {
        "platform_granted": 0,
        "legacy_pre_grant": 0,
        "self_paid": 0,
        "none": 0,
        "gifted": 0,
        "invalid": 0,
    }
    for run in runs:
        sm = run.get("standard_metrics")
        if not isinstance(sm, dict):
            counts["invalid"] += 1
            continue
        source = sm.get("subscription_grant_source")
        if source == "self-paid":
            counts["self_paid"] += 1
        elif source == "none":
            counts["none"] += 1
        elif source == "gifted":
            counts["gifted"] += 1
        valid_platform = (
            sm.get("subscription_granted") is True
            and source == "platform"
            and run.get("legacy_pre_grant_rule") is not True
            and run.get("not_a_grant") is not True
        )
        valid_legacy = (
            run.get("legacy_pre_grant_rule") is True
            and sm.get("subscription_granted") is False
            and source in {"self-paid", "none"}
        )
        if valid_platform:
            counts["platform_granted"] += 1
        elif valid_legacy:
            counts["legacy_pre_grant"] += 1
        else:
            counts["invalid"] += 1
    return counts


def weighted_total(axes, weights) -> float:
    weighted = 0.0
    weight_sum = 0.0
    for axis in AXIS_ORDER:
        weight = weights.get(axis, 0)
        if (
            isinstance(weight, (int, float))
            and not isinstance(weight, bool)
            and weight > 0
        ):
            weighted += float(axes.get(axis, 0)) * float(weight)
            weight_sum += float(weight)
    if weight_sum <= 0:
        return 0.0
    return max(0.0, min(100.0, weighted / weight_sum))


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
        self.assertEqual(normalize_ws(qualification), CANONICAL_QUALIFICATION)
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
        self.assertEqual(normalize_ws(qualification), CANONICAL_QUALIFICATION)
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
            any("qualification" in error for error in errors), errors
        )

        weak = "Runs qualify when fair."
        weak_taxonomy = copy.deepcopy(self.taxonomy)
        weak_taxonomy["qualification"] = weak
        errors = VALIDATOR.validate_taxonomy(weak_taxonomy)
        self.assertTrue(errors)
        self.assertTrue(
            any("qualification" in error for error in errors), errors
        )
        weak_manifest = copy.deepcopy(self.manifest)
        weak_manifest["rules"]["qualification"] = weak
        errors, _ = VALIDATOR.validate_manifest(
            weak_manifest, DATA, TAXONOMY_PATH, weak_taxonomy
        )
        self.assertTrue(
            any("qualification" in error for error in errors), errors
        )

        reversed_rule = (
            "A run qualifies when its subscription was gifted rather than "
            "granted by the platform itself."
        )
        reversed_taxonomy = copy.deepcopy(self.taxonomy)
        reversed_taxonomy["qualification"] = reversed_rule
        errors = VALIDATOR.validate_taxonomy(reversed_taxonomy)
        self.assertTrue(
            any("qualification" in error for error in errors), errors
        )
        reversed_manifest = copy.deepcopy(self.manifest)
        reversed_manifest["rules"]["qualification"] = reversed_rule
        errors, _ = VALIDATOR.validate_manifest(
            reversed_manifest, DATA, TAXONOMY_PATH, reversed_taxonomy
        )
        self.assertTrue(
            any("qualification" in error for error in errors), errors
        )

        top_level_wrong = copy.deepcopy(self.manifest)
        top_level_wrong["qualification"] = reversed_rule
        errors, _ = VALIDATOR.validate_manifest(
            top_level_wrong, DATA, TAXONOMY_PATH
        )
        self.assertTrue(
            any("qualification" in error for error in errors), errors
        )

        bad_provider = copy.deepcopy(self.manifest)
        bad_provider["provider"] = "Example Provider"
        errors, _ = VALIDATOR.validate_manifest(
            bad_provider, DATA, TAXONOMY_PATH
        )
        self.assertTrue(any("provider" in error for error in errors), errors)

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
        "board-status-chips",
        "board-qualification-chips",
        "taxonomy",
        "taxonomy-body",
        "metrics-report-body",
        "rubric-body",
    }
    CHIP_CONTAINERS = {
        "board-category-chips",
        "board-variant-chips",
        "board-status-chips",
        "board-qualification-chips",
    }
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

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids: dict[str, dict[str, str | None]] = {}
        self.board_headers: list[str] = []
        self.rows: list[dict] = []
        self.category_chips: list[dict] = []
        self.variant_chips: list[dict] = []
        self.status_chips: list[dict] = []
        self.qualification_chips: list[dict] = []
        self.taxonomy_text: list[str] = []
        self.report_text: list[str] = []
        self.rubric_text: list[str] = []
        self.coverage_rows: list[dict] = []
        self.rubric_axes: list[dict] = []
        self.taxonomy_variants: list[dict] = []
        self.qualification_tiers: list[dict] = []
        self.board_quals: list[dict] = []
        self.run_sources: list[dict] = []
        self.glossary_rows: list[dict] = []
        self.progressbars: list[dict] = []
        self.coverage_bars: list[dict] = []
        self.rubric_bars: list[dict] = []
        self.rubric_total: str | None = None
        self._open_containers: list[tuple[str, str, int]] = []
        self._tag_stack: list[str] = []
        self._open_text_captures: list[dict] = []
        self._active_tier: dict | None = None
        self._in_board_table = False
        self._in_thead = False
        self._in_th = False
        self._th_text: list[str] = []
        self._current_row = None

    def _current_container(self):
        return self._open_containers[-1][1] if self._open_containers else None

    def handle_starttag(self, tag, attrs):
        attrs_map = dict(attrs)
        if tag not in self.VOID_TAGS:
            self._tag_stack.append(tag)
        elem_id = attrs_map.get("id")
        if elem_id:
            self.ids.setdefault(elem_id, attrs_map)
        if elem_id in self.TARGET_CONTAINERS:
            self._open_containers.append((tag, elem_id, len(self._tag_stack)))
        if "data-rubric-total" in attrs_map:
            self.rubric_total = attrs_map.get("data-rubric-total")
        if "data-report-qualification" in attrs_map:
            capture = {
                "key": attrs_map.get("data-report-qualification"),
                "attrs": attrs_map,
                "text": [],
                "depth": 0,
            }
            self.qualification_tiers.append(capture)
            self._active_tier = capture
        if self._active_tier is not None:
            self._active_tier["depth"] += 1
        classes = (attrs_map.get("class") or "").split()
        if "coverage-row" in classes:
            self.coverage_rows.append(attrs_map)
        if "rubric-axis" in classes:
            self.rubric_axes.append(attrs_map)
        if "glossary-row" in classes:
            self.glossary_rows.append(attrs_map)
        if attrs_map.get("role") == "progressbar":
            self.progressbars.append(attrs_map)
        if "coverage-bar" in classes:
            self.coverage_bars.append(attrs_map)
        if "rubric-bar" in classes:
            self.rubric_bars.append(attrs_map)
        row_id = (
            self._current_row["attrs"].get("data-run-id")
            if self._current_row is not None
            else None
        )
        if "board-qual" in classes:
            capture = {"row_id": row_id, "attrs": attrs_map, "text": []}
            self.board_quals.append(capture)
            self._open_text_captures.append(
                {"capture": capture, "depth": len(self._tag_stack)}
            )
        if tag == "a" and "run-source" in classes:
            capture = {"row_id": row_id, "attrs": attrs_map, "text": []}
            self.run_sources.append(capture)
            self._open_text_captures.append(
                {"capture": capture, "depth": len(self._tag_stack)}
            )
        if (
            tag == "li"
            and "data-variant" in attrs_map
            and self._current_container() in {"taxonomy", "taxonomy-body"}
        ):
            self.taxonomy_variants.append(attrs_map)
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
            elif container in {"board-status-chips", "board-qualification-chips"}:
                capture = {"attrs": attrs_map, "text": []}
                if container == "board-status-chips":
                    self.status_chips.append(capture)
                else:
                    self.qualification_chips.append(capture)
                self._open_text_captures.append(
                    {"capture": capture, "depth": len(self._tag_stack)}
                )

    def handle_endtag(self, tag):
        if self._active_tier is not None:
            self._active_tier["depth"] -= 1
            if self._active_tier["depth"] <= 0:
                self._active_tier = None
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
        if tag not in self.VOID_TAGS:
            if self._tag_stack:
                if self._tag_stack[-1] == tag:
                    self._tag_stack.pop()
                else:
                    for index in range(len(self._tag_stack) - 1, -1, -1):
                        if self._tag_stack[index] == tag:
                            del self._tag_stack[index:]
                            break
            while (
                self._open_containers
                and self._open_containers[-1][2] > len(self._tag_stack)
            ):
                self._open_containers.pop()
            self._open_text_captures = [
                item
                for item in self._open_text_captures
                if item["depth"] <= len(self._tag_stack)
            ]

    def handle_data(self, data):
        if self._in_th:
            self._th_text.append(data)
        container = self._current_container()
        if container in {"taxonomy", "taxonomy-body"}:
            self.taxonomy_text.append(data)
        elif container == "metrics-report-body":
            self.report_text.append(data)
        elif container == "rubric-body":
            self.rubric_text.append(data)
        if self._active_tier is not None:
            self._active_tier["text"].append(data)
        for item in self._open_text_captures:
            item["capture"]["text"].append(data)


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
  "qualificationOf",
  "isLegacyEvidenceRun",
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

assert.equal(board.qualificationOf(quotaRun), "platform-granted");
assert.equal(board.qualificationOf(retiredRun), "platform-granted");
const legacyLiveRun = makeRun(
  {
    cost_basis: "free-tier",
    budget_usd: 0,
    subscription_granted: false,
    subscription_grant_source: "self-paid",
    status: "live",
  },
  {
    id: "legacy-live-1",
    category: "fleet",
    category_variant: "quota-fleet",
    status: "live",
    budget_usd: 0,
  }
);
assert.equal(board.qualificationOf(legacyLiveRun), "legacy-pre-grant");
assert.equal(
  board.isLegacyEvidenceRun(
    makeRun({}, { id: "legacy-flag", legacy_pre_grant_rule: true })
  ),
  true
);
assert.equal(
  board.isLegacyEvidenceRun(
    makeRun({ subscription_grant_source: "none" }, { id: "legacy-source" })
  ),
  true
);
assert.equal(board.isLegacyEvidenceRun(quotaRun), false);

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
assert.deepEqual(filters.statuses, [
  { slug: "closed", label: "Closed", count: 5 },
  { slug: "live", label: "Live", count: 0 },
  { slug: "announced", label: "Announced", count: 0 },
]);
assert.deepEqual(filters.qualifications, [
  { slug: "platform-granted", label: "Platform-granted", count: 5 },
  { slug: "legacy-pre-grant", label: "Legacy pre-grant", count: 0 },
]);

const mixedFilters = board.boardFilters(taxonomy, [quotaRun, legacyLiveRun]);
assert.deepEqual(mixedFilters.statuses, [
  { slug: "closed", label: "Closed", count: 1 },
  { slug: "live", label: "Live", count: 1 },
  { slug: "announced", label: "Announced", count: 0 },
]);
assert.deepEqual(mixedFilters.qualifications, [
  { slug: "platform-granted", label: "Platform-granted", count: 1 },
  { slug: "legacy-pre-grant", label: "Legacy pre-grant", count: 1 },
]);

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
assert.equal(board.matchRun(legacyLiveRun, { status: "live" }), true);
assert.equal(board.matchRun(legacyLiveRun, { status: "closed" }), false);
assert.equal(board.matchRun(legacyLiveRun, { status: "announced" }), false);
assert.equal(
  board.matchRun(legacyLiveRun, { qualification: "legacy-pre-grant" }),
  true
);
assert.equal(
  board.matchRun(legacyLiveRun, { qualification: "platform-granted" }),
  false
);
assert.equal(
  board.matchRun(quotaRun, {
    status: "closed",
    qualification: "platform-granted",
  }),
  true
);
const explicitQualRun = makeRun(
  {},
  {
    id: "explicit-qual",
    category: "fleet",
    category_variant: "quota-fleet",
    qualification: "legacy-pre-grant",
  }
);
assert.equal(
  board.matchRun(explicitQualRun, { qualification: "legacy-pre-grant" }),
  true
);
assert.equal(
  board.matchRun(explicitQualRun, { qualification: "platform-granted" }),
  false
);

assert.deepEqual(
  board.parseBoardHash("#board?category=fleet&variant=quota-fleet", taxonomy),
  { category: "fleet", variant: "quota-fleet", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=fleets&variant=quota", taxonomy),
  { category: "fleet", variant: "quota-fleet", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=bogus&variant=also-bogus", taxonomy),
  { category: "", variant: "", status: "", qualification: "" }
);
assert.deepEqual(board.parseBoardHash("#thesis", taxonomy), {
  category: "",
  variant: "",
  status: "",
  qualification: "",
});
assert.deepEqual(
  board.parseBoardHash("#board?category=old&variant=old-variant", taxonomy),
  { category: "", variant: "", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=fleet&variant=retired-fleet", taxonomy),
  { category: "fleet", variant: "", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?category=fleet&variant=quota-fleet&status=live&qualification=legacy-pre-grant",
    taxonomy
  ),
  {
    category: "fleet",
    variant: "quota-fleet",
    status: "live",
    qualification: "legacy-pre-grant",
  }
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?status=announced&qualification=platform-granted",
    taxonomy
  ),
  {
    category: "",
    variant: "",
    status: "announced",
    qualification: "platform-granted",
  }
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?category=fleet&status=bogus&qualification=bogus",
    taxonomy
  ),
  { category: "fleet", variant: "", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?category=bogus&status=live&qualification=legacy-pre-grant",
    taxonomy
  ),
  {
    category: "",
    variant: "",
    status: "live",
    qualification: "legacy-pre-grant",
  }
);

assert.equal(
  board.serializeBoardHash({ category: "fleet", variant: "quota-fleet" }),
  "#board?category=fleet&variant=quota-fleet"
);
assert.equal(board.serializeBoardHash({}), "#board");
assert.equal(board.serializeBoardHash({ category: "", variant: "" }), "#board");
assert.equal(
  board.serializeBoardHash({
    qualification: "legacy-pre-grant",
    status: "closed",
    variant: "quota-fleet",
    category: "fleet",
  }),
  "#board?category=fleet&variant=quota-fleet&status=closed&qualification=legacy-pre-grant"
);
assert.equal(
  board.serializeBoardHash({ qualification: "platform-granted" }),
  "#board?qualification=platform-granted"
);
assert.equal(
  board.serializeBoardHash({
    category: "",
    variant: "",
    status: "",
    qualification: "",
  }),
  "#board"
);
const roundtrip = board.parseBoardHash(
  board.serializeBoardHash({ category: "fleet", variant: "quota-fleet" }),
  taxonomy
);
assert.deepEqual(roundtrip, {
  category: "fleet",
  variant: "quota-fleet",
  status: "",
  qualification: "",
});
const fullRoundtrip = board.parseBoardHash(
  board.serializeBoardHash({
    category: "fleet",
    variant: "quota-fleet",
    status: "closed",
    qualification: "legacy-pre-grant",
  }),
  taxonomy
);
assert.deepEqual(fullRoundtrip, {
  category: "fleet",
  variant: "quota-fleet",
  status: "closed",
  qualification: "legacy-pre-grant",
});
"""


REPORT_HARNESS = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import { pathToFileURL } from "node:url";

const reportModule = await import(pathToFileURL(process.env.REPORT_JS).href);

const EXPECTED_FIELDS = [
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
const AXIS_NAMES = [
  "honesty",
  "completeness",
  "consistency",
  "compatibility",
  "ux",
  "tests",
  "docs",
];
const EXPECTED_LABELS = {
  honesty: "Honesty",
  completeness: "Completeness",
  consistency: "Consistency",
  compatibility: "Compatibility",
  ux: "UX",
  tests: "Tests",
  docs: "Docs",
};
const EXPECTED_DESCRIPTIONS = {
  honesty: "grant and qualification truth, API ceiling, null pairs and bounds",
  completeness: "standard_metrics presence and documented evidence fill",
  consistency: "unique run ids, category/variant resolution and manifest linkage",
  compatibility: "active variant coverage, provider wildcard and taxonomy lifecycle",
  ux: "taxonomy metadata coverage and per-run display readiness",
  tests: "verification-readiness signals (ceiling anchor, rule parity, linkage)",
  docs: "metadata and qualification documentation coverage",
};
const EXPECTED_WEIGHTS = {
  honesty: 20,
  completeness: 15,
  consistency: 15,
  compatibility: 15,
  ux: 15,
  tests: 12,
  docs: 8,
};

// --- Exports and constants -------------------------------------------------
for (const name of [
  "STANDARD_METRIC_FIELDS",
  "METRIC_FIELD_LABELS",
  "DEFAULT_WEIGHTS",
  "AXIS_LABELS",
  "AXIS_DESCRIPTIONS",
  "CANONICAL_QUALIFICATION_RULE",
]) {
  assert.ok(name in reportModule, `report.js must export ${name}`);
}
for (const name of [
  "buildReport",
  "scoreDataset",
  "gateCandidate",
  "qualificationMentionsRule",
]) {
  assert.equal(
    typeof reportModule[name],
    "function",
    `report.js must export function ${name}`
  );
}

assert.deepEqual([...reportModule.STANDARD_METRIC_FIELDS], EXPECTED_FIELDS);
assert.equal(reportModule.STANDARD_METRIC_FIELDS.length, 17);
assert.deepEqual(
  Object.keys(reportModule.METRIC_FIELD_LABELS).sort(),
  [...EXPECTED_FIELDS].sort(),
  "METRIC_FIELD_LABELS must cover every standard_metrics field"
);
for (const field of EXPECTED_FIELDS) {
  const label = reportModule.METRIC_FIELD_LABELS[field];
  assert.equal(typeof label, "string", `label for ${field} must be a string`);
  assert.ok(label.trim().length > 0, `label for ${field} must be non-empty`);
}
assert.deepEqual(reportModule.DEFAULT_WEIGHTS, EXPECTED_WEIGHTS);
const weightSum = Object.values(reportModule.DEFAULT_WEIGHTS).reduce(
  (sum, value) => sum + value,
  0
);
assert.equal(weightSum, 100, "DEFAULT_WEIGHTS must sum to 100");
assert.deepEqual(reportModule.AXIS_LABELS, EXPECTED_LABELS);
assert.deepEqual(reportModule.AXIS_DESCRIPTIONS, EXPECTED_DESCRIPTIONS);
for (const axis of AXIS_NAMES) {
  assert.equal(typeof reportModule.AXIS_DESCRIPTIONS[axis], "string");
  assert.ok(reportModule.AXIS_DESCRIPTIONS[axis].trim().length > 0);
}

const providerTokens = JSON.parse(process.env.PROVIDER_TOKENS || "[]");
function tokenInText(token, text) {
  const lowered = String(text).toLowerCase();
  const needle = token.toLowerCase();
  if (needle.length >= 4) return lowered.includes(needle);
  return new RegExp(
    `(?<![a-z0-9])${needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![a-z0-9])`
  ).test(lowered);
}
function collectStrings(value, out = []) {
  if (typeof value === "string") {
    out.push(value);
  } else if (Array.isArray(value)) {
    for (const item of value) collectStrings(item, out);
  } else if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) {
      out.push(key);
      collectStrings(item, out);
    }
  }
  return out;
}
function assertNoProviderTokens(value, context) {
  for (const text of collectStrings(value)) {
    for (const token of providerTokens) {
      assert.equal(
        tokenInText(token, text),
        false,
        `${context}: provider token ${JSON.stringify(token)} leaked in ${JSON.stringify(text)}`
      );
    }
  }
}
assertNoProviderTokens(
  [
    ...Object.values(reportModule.METRIC_FIELD_LABELS),
    ...Object.values(reportModule.AXIS_LABELS),
    ...Object.values(reportModule.AXIS_DESCRIPTIONS),
    ...reportModule.STANDARD_METRIC_FIELDS,
    ...AXIS_NAMES,
  ],
  "report.js constants"
);

// --- Synthetic buildReport fixture ----------------------------------------
function makeSm(overrides = {}) {
  return {
    cost_basis: "prepaid-subscription-fee",
    budget_usd: 100,
    wall_clock_hours: 1.5,
    clock_basis: "measured-at-close",
    mode: "agent",
    parallelization: "2 seats",
    parallel_units: 2,
    parallel_unit_label: "concurrent-agents",
    meter_kind: "api-budget",
    meter_used_percent: 0,
    meter_window_minutes: null,
    tokens_total: null,
    value_usd: null,
    value_kind: null,
    subscription_granted: true,
    subscription_grant_source: "platform",
    status: "closed",
    ...overrides,
  };
}
const QUALIFICATION =
  "A run qualifies only when its subscription was granted by the platform itself — not gifted, borrowed, shared, or token-abused.";
assert.equal(
  reportModule.CANONICAL_QUALIFICATION_RULE,
  QUALIFICATION,
  "report.js canonical qualification rule export must match the frozen contract"
);
assert.equal(reportModule.qualificationMentionsRule(QUALIFICATION), true);
assert.equal(
  reportModule.qualificationMentionsRule(
    `  ${QUALIFICATION.replace(/ /g, "  ")}\n`
  ),
  true,
  "normalized whitespace around the canonical rule must be accepted"
);
assert.equal(
  reportModule.qualificationMentionsRule(
    "A run qualifies when its subscription was gifted rather than granted by the platform itself."
  ),
  false,
  "reversed qualification wording must be rejected"
);
assert.equal(
  reportModule.qualificationMentionsRule(
    "A run qualifies only when its subscription was granted by the platform itself — not gifted."
  ),
  false,
  "shortened qualification wording must be rejected"
);
assert.equal(reportModule.qualificationMentionsRule("Runs qualify when fair."), false);
const syntheticTaxonomy = {
  schema: "speedrun.categories/1",
  provider: "*",
  qualification: QUALIFICATION,
  categories: {
    seed: {
      label: "Seed",
      description: "Seed category.",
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
    fleet: {
      label: "Fleet",
      description: "Fleet category.",
      order: 20,
      status: "active",
      aliases: [],
      variants: {
        "quota-fleet": {
          label: "Quota fleet",
          description: "Quota fleet variant.",
          order: 10,
          status: "active",
          aliases: [],
        },
        "budget-fleet": {
          label: "Budget fleet",
          description: "Budget fleet variant.",
          order: 20,
          status: "active",
          aliases: [],
        },
      },
    },
    empty: {
      label: "Empty",
      description: "Zero-run category.",
      order: 30,
      status: "proposed",
      aliases: [],
      variants: {
        "empty-variant": {
          label: "Empty variant",
          description: "Variant with no runs yet.",
          order: 10,
          status: "proposed",
          aliases: [],
        },
      },
    },
  },
};
const syntheticManifest = {
  schema: "speedrun.fixtures/1",
  provider: "*",
  qualification: QUALIFICATION,
  rules: { qualification: QUALIFICATION },
  limits: {
    api_run_ceiling_usd: 200,
    api_run_ceiling_basis: "Synthetic test ceiling",
  },
  runs: [
    "runs/r1.json",
    "runs/r2.json",
    "runs/r3.json",
    "runs/r4.json",
    "runs/r5.json",
    "runs/r6.json",
    "runs/r7.json",
    "runs/r8.json",
    "runs/r9.json",
  ],
};
function makeFixtureRun(id, category, variant, sm, top = {}) {
  const run = {
    id,
    provider: "*",
    category,
    category_variant: variant,
    status: sm ? sm.status : top.status,
    budget_usd: sm ? sm.budget_usd : null,
    ...top,
  };
  if (sm) run.standard_metrics = sm;
  return run;
}
const syntheticRuns = [
  makeFixtureRun(
    "r-api-within",
    "fleet",
    "budget-fleet",
    makeSm({ cost_basis: "usd-api-cap", budget_usd: 200 })
  ),
  makeFixtureRun(
    "r-api-over-legacy",
    "fleet",
    "budget-fleet",
    makeSm({
      cost_basis: "usd-api-cap",
      budget_usd: 300,
      wall_clock_hours: 1.0,
      value_usd: 1500,
      value_kind: "extrapolated-savings",
    }),
    { legacy_over_ceiling: true }
  ),
  makeFixtureRun(
    "r-api-over-unflagged",
    "fleet",
    "budget-fleet",
    makeSm({
      cost_basis: "usd-api-cap",
      budget_usd: 250,
      wall_clock_hours: 2.0,
    })
  ),
  makeFixtureRun(
    "r-legacy-self",
    "seed",
    "subscription-burn",
    makeSm({
      subscription_granted: false,
      subscription_grant_source: "self-paid",
      budget_usd: 99,
      wall_clock_hours: 20.0,
      clock_basis: "self-reported-estimate",
      parallel_units: 4,
      parallel_unit_label: "l1-seats",
      meter_kind: "subscription-burn",
      meter_used_percent: null,
      tokens_total: 1000,
    }),
    { legacy_pre_grant_rule: true, not_a_grant: true }
  ),
  makeFixtureRun(
    "r-legacy-free",
    "fleet",
    "quota-fleet",
    makeSm({
      cost_basis: "free-tier",
      budget_usd: 0,
      subscription_granted: false,
      subscription_grant_source: "none",
      status: "live",
      wall_clock_hours: null,
      clock_basis: null,
      parallel_units: null,
      parallel_unit_label: null,
      meter_kind: "free-quota",
      meter_used_percent: null,
    }),
    { legacy_pre_grant_rule: true, not_a_grant: true }
  ),
  makeFixtureRun(
    "r-gifted",
    "fleet",
    "quota-fleet",
    makeSm({
      budget_usd: 20,
      subscription_granted: true,
      subscription_grant_source: "gifted",
      wall_clock_hours: 1.0,
      clock_basis: "declared-window",
      parallel_units: 1,
      parallel_unit_label: "peers",
      meter_kind: "monthly-included",
      meter_used_percent: 50,
      meter_window_minutes: 43200,
      value_usd: 10,
      value_kind: "expected-claim",
    })
  ),
  makeFixtureRun(
    "r-paid-unknown",
    "seed",
    "subscription-burn",
    makeSm({
      cost_basis: "paid-plan-price-unknown",
      budget_usd: null,
      wall_clock_hours: 3.0,
      clock_basis: "measured-at-close",
      meter_kind: null,
      meter_used_percent: null,
    })
  ),
  makeFixtureRun(
    "r-missing-sm",
    "seed",
    "subscription-burn",
    null,
    { status: "announced" }
  ),
  makeFixtureRun(
    "r-announced-platform",
    "fleet",
    "quota-fleet",
    makeSm({
      cost_basis: "free-tier",
      budget_usd: 0,
      status: "announced",
      wall_clock_hours: null,
      clock_basis: null,
      parallel_units: null,
      parallel_unit_label: null,
      meter_kind: "free-quota",
      meter_used_percent: null,
    })
  ),
];

const report = reportModule.buildReport(
  syntheticRuns,
  syntheticTaxonomy,
  syntheticManifest
);
assert.deepEqual(report.dataset, {
  runs: 9,
  categories: 3,
  variants: 4,
  variants_covered: 3,
  coverage: {
    variants_covered: 3,
    variants_total: 4,
    categories_covered: 2,
    categories_total: 3,
    runs_with_standard_metrics: 8,
  },
});
assert.deepEqual(report.status_counts, {
  closed: 6,
  live: 1,
  announced: 2,
});
assert.equal(Object.hasOwn(report.status_counts, "missing"), false);
assert.deepEqual(Object.keys(report.category_counts).sort(), [
  "empty",
  "fleet",
  "seed",
]);
assert.equal(report.category_counts.seed.label, "Seed");
assert.equal(report.category_counts.seed.count, 3);
assert.equal(report.category_counts.seed.variants["subscription-burn"], 3);
assert.equal(report.category_counts.fleet.label, "Fleet");
assert.equal(report.category_counts.fleet.count, 6);
assert.equal(report.category_counts.fleet.variants["quota-fleet"], 3);
assert.equal(report.category_counts.fleet.variants["budget-fleet"], 3);
assert.deepEqual(report.category_counts.empty, {
  label: "Empty",
  count: 0,
  variants: { "empty-variant": 0 },
});
assert.equal(Object.hasOwn(report.budget_classes, "negative"), false);
assert.equal(report.budget_classes.null, 2);
assert.equal(report.budget_classes.zero, 2);
assert.equal(report.budget_classes.positive, 5);
assert.deepEqual(report.budget_classes.cost_basis, {
  "prepaid-subscription-fee": 2,
  "usd-api-cap": 3,
  "paid-plan-price-unknown": 1,
  "free-tier": 2,
});
assert.deepEqual(report.qualification, {
  platform_granted: 5,
  legacy_pre_grant: 2,
  self_paid: 1,
  none: 1,
  gifted: 1,
  invalid: 2,
});
assert.deepEqual(report.api_ceiling, {
  ceiling_usd: 200,
  within: 1,
  legacy_over: 1,
  over_unflagged: 1,
});
assert.deepEqual(
  Object.keys(report.standard_metrics_null_coverage),
  EXPECTED_FIELDS
);
assert.deepEqual(report.standard_metrics_null_coverage, {
  cost_basis: 8,
  budget_usd: 7,
  wall_clock_hours: 6,
  clock_basis: 6,
  mode: 8,
  parallelization: 8,
  parallel_units: 6,
  parallel_unit_label: 6,
  meter_kind: 7,
  meter_used_percent: 4,
  meter_window_minutes: 1,
  tokens_total: 1,
  value_usd: 2,
  value_kind: 2,
  subscription_granted: 8,
  subscription_grant_source: 8,
  status: 8,
});
assert.deepEqual(report.value_kinds, {
  "measured-savings": 0,
  "extrapolated-savings": 1,
  "expected-claim": 1,
  null: 7,
});
assert.equal(report.comparability.flat_cross_category_ranking, false);
assert.ok(
  report.comparability.note.includes("no flat cross-category ranking"),
  report.comparability.note
);
assert.equal(report.comparability.categories.seed.count, 3);
assert.equal(report.comparability.categories.seed.variants_with_runs, 1);
assert.equal(
  report.comparability.categories.seed.note,
  "Compare runs only within Seed (3 run(s), 1 variant(s) with runs); do not rank against other categories."
);
assert.equal(report.comparability.categories.fleet.count, 6);
assert.equal(report.comparability.categories.fleet.variants_with_runs, 2);
assert.equal(
  report.comparability.categories.fleet.note,
  "Compare runs only within Fleet (6 run(s) across 2 variants with runs); variants are not interchangeable, and no cross-category ranking is valid."
);
assert.equal(report.comparability.categories.empty.count, 0);
assert.equal(report.comparability.categories.empty.variants_with_runs, 0);
assert.equal(
  report.comparability.categories.empty.note,
  "No runs yet in Empty; nothing to compare."
);
assert.deepEqual(
  reportModule.buildReport(syntheticRuns, syntheticTaxonomy, syntheticManifest),
  report,
  "buildReport must be deterministic"
);
assertNoProviderTokens(report, "synthetic report");

// Empty/missing inputs and missing ceiling behavior.
const emptyReport = reportModule.buildReport([], syntheticTaxonomy, {});
assert.equal(emptyReport.dataset.runs, 0);
assert.equal(emptyReport.api_ceiling.ceiling_usd, null);
assert.equal(emptyReport.qualification.invalid, 0);
assert.equal(
  emptyReport.comparability.categories.seed.note,
  "No runs yet in Seed; nothing to compare."
);
for (const field of EXPECTED_FIELDS) {
  assert.equal(emptyReport.standard_metrics_null_coverage[field], 0);
}
const missingArraysReport = reportModule.buildReport(
  undefined,
  syntheticTaxonomy,
  undefined
);
assert.equal(missingArraysReport.dataset.runs, 0);
assert.equal(missingArraysReport.dataset.categories, 3);
assert.equal(missingArraysReport.category_counts.seed.count, 0);
assert.equal(missingArraysReport.api_ceiling.ceiling_usd, null);
const noSmBudget = reportModule.buildReport(
  [
    {
      id: "r-no-sm-budget",
      provider: "*",
      category: "seed",
      category_variant: "subscription-burn",
      status: "closed",
      budget_usd: 42,
    },
  ],
  syntheticTaxonomy,
  syntheticManifest
);
assert.equal(noSmBudget.budget_classes.positive, 1);
assert.equal(noSmBudget.budget_classes.null, 0);
assert.equal(noSmBudget.standard_metrics_null_coverage.budget_usd, 0);
assert.equal(noSmBudget.qualification.invalid, 1);
const missingCeilingReport = reportModule.buildReport(
  [
    makeFixtureRun(
      "r-flagged",
      "fleet",
      "budget-fleet",
      makeSm({ cost_basis: "usd-api-cap", budget_usd: 300 }),
      { legacy_over_ceiling: true }
    ),
    makeFixtureRun(
      "r-unflagged",
      "fleet",
      "budget-fleet",
      makeSm({ cost_basis: "usd-api-cap", budget_usd: 250 })
    ),
  ],
  syntheticTaxonomy,
  {}
);
assert.equal(missingCeilingReport.api_ceiling.ceiling_usd, null);
assert.equal(missingCeilingReport.api_ceiling.within, 0);
assert.equal(missingCeilingReport.api_ceiling.legacy_over, 1);
assert.equal(missingCeilingReport.api_ceiling.over_unflagged, 0);

// --- scoreDataset properties ----------------------------------------------
const clone = (value) => JSON.parse(JSON.stringify(value));
const round2 = (value) => {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0;
  const clamped = Math.max(0, Math.min(100, value));
  return Math.round(clamped * 100) / 100;
};
function expectedTotal(axes, weights) {
  let weighted = 0;
  let weightSum = 0;
  for (const axis of AXIS_NAMES) {
    const raw = weights == null ? reportModule.DEFAULT_WEIGHTS[axis] : weights[axis];
    if (typeof raw === "number" && Number.isFinite(raw) && raw > 0) {
      weighted += axes[axis] * raw;
      weightSum += raw;
    }
  }
  return weightSum > 0 ? round2(weighted / weightSum) : 0;
}
function assertScoreShape(score, context) {
  assert.deepEqual(Object.keys(score).sort(), ["axes", "total"], context);
  assert.deepEqual(
    Object.keys(score.axes).sort(),
    [...AXIS_NAMES].sort(),
    context
  );
  for (const axis of AXIS_NAMES) {
    const value = score.axes[axis];
    assert.equal(typeof value, "number", `${context} ${axis}`);
    assert.ok(Number.isFinite(value), `${context} ${axis} finite`);
    assert.ok(value >= 0 && value <= 100, `${context} ${axis}=${value}`);
    assert.ok(
      Math.abs(value - round2(value)) < 1e-9,
      `${context} ${axis} must be rounded to 2 decimals`
    );
  }
  assert.equal(typeof score.total, "number", `${context} total`);
  assert.ok(Number.isFinite(score.total), `${context} total finite`);
  assert.ok(score.total >= 0 && score.total <= 100, `${context} total=${score.total}`);
  assert.ok(
    Math.abs(score.total - round2(score.total)) < 1e-9,
    `${context} total must be rounded to 2 decimals`
  );
}

const cleanTaxonomy = {
  schema: "speedrun.categories/1",
  provider: "*",
  qualification: QUALIFICATION,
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
  qualification: QUALIFICATION,
  rules: { qualification: QUALIFICATION },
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
assertScoreShape(cleanScore, "clean synthetic score");
for (const axis of AXIS_NAMES) {
  assert.equal(cleanScore.axes[axis], 100, `clean ${axis}`);
}
assert.equal(cleanScore.total, 100, "clean synthetic dataset must reach 100");
assert.deepEqual(
  reportModule.scoreDataset(cleanRuns, cleanTaxonomy, cleanManifest),
  cleanScore,
  "scoreDataset must be deterministic"
);

const missingDocManifest = clone(cleanManifest);
delete missingDocManifest.schema;
delete missingDocManifest.qualification;
const missingDocScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  missingDocManifest
);
assertScoreShape(missingDocScore, "missing doc manifest score");
assert.ok(missingDocScore.axes.docs < 100, "missing doc fields penalize docs");
assert.ok(
  missingDocScore.axes.tests < 100,
  "missing top-level qualification penalizes tests"
);
assert.ok(
  missingDocScore.axes.completeness < 100,
  "missing manifest doc fields penalize completeness"
);
assert.ok(missingDocScore.total < cleanScore.total);
assert.equal(
  reportModule.gateCandidate(missingDocScore, cleanScore),
  true,
  "improved clean score must be promotable"
);
assert.equal(reportModule.gateCandidate(cleanScore, missingDocScore), false);

const brokenQualificationManifest = clone(cleanManifest);
brokenQualificationManifest.rules.qualification = "";
const brokenRulesScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  brokenQualificationManifest
);
assert.ok(
  brokenRulesScore.axes.docs < 100,
  "mismatched rules qualification must penalize docs"
);
assert.ok(brokenRulesScore.total < cleanScore.total);

const brokenTaxonomy = clone(cleanTaxonomy);
brokenTaxonomy.qualification = "";
const brokenTaxScore = reportModule.scoreDataset(
  cleanRuns,
  brokenTaxonomy,
  cleanManifest
);
assert.ok(
  brokenTaxScore.axes.docs < 100,
  "missing qualification rule must penalize docs"
);
assert.ok(
  brokenTaxScore.axes.tests < 100,
  "missing qualification rule must penalize tests"
);
assert.ok(brokenTaxScore.total < cleanScore.total);

const reversedRule =
  "A run qualifies when its subscription was gifted rather than granted by the platform itself.";
const reversedTaxonomy = clone(cleanTaxonomy);
reversedTaxonomy.qualification = reversedRule;
const reversedManifest = clone(cleanManifest);
reversedManifest.qualification = reversedRule;
reversedManifest.rules.qualification = reversedRule;
const reversedScore = reportModule.scoreDataset(
  cleanRuns,
  reversedTaxonomy,
  reversedManifest
);
assertScoreShape(reversedScore, "reversed qualification rule score");
assert.ok(
  reversedScore.axes.tests < 100,
  "reversed qualification rule must penalize tests"
);
assert.ok(
  reversedScore.axes.docs < 100,
  "reversed qualification rule must penalize docs"
);
assert.ok(reversedScore.total < cleanScore.total);

const wrongManifestQualification = clone(cleanManifest);
wrongManifestQualification.qualification = reversedRule;
const wrongManifestScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  wrongManifestQualification
);
assertScoreShape(wrongManifestScore, "wrong manifest qualification score");
assert.ok(
  wrongManifestScore.axes.completeness < cleanScore.axes.completeness,
  "present-but-wrong manifest qualification must not earn completeness credit"
);
assert.ok(
  wrongManifestScore.axes.tests < cleanScore.axes.tests,
  "mismatched manifest qualification must penalize tests"
);
assert.ok(
  wrongManifestScore.axes.docs < cleanScore.axes.docs,
  "mismatched manifest qualification must penalize docs"
);

const noBasisManifest = clone(cleanManifest);
noBasisManifest.limits.api_run_ceiling_basis = "";
const noBasisScore = reportModule.scoreDataset(
  cleanRuns,
  cleanTaxonomy,
  noBasisManifest
);
assert.ok(noBasisScore.axes.honesty < 100);
assert.ok(noBasisScore.axes.docs < 100);
assert.ok(noBasisScore.total < cleanScore.total);

// --- gateCandidate cases ---------------------------------------------------
const gate = reportModule.gateCandidate;
const before = { axes: {}, total: 50.0 };
assert.equal(gate(before, { total: 50.01 }), true);
assert.equal(gate(before, { total: 60.0, errors: 0 }), true);
assert.equal(gate(before, { total: 60.0, errors: [] }), true);
assert.equal(gate(before, { total: 60.0, errors: null }), true);
assert.equal(gate(before, { total: 60.0, errors: false }), true);
assert.equal(gate(before, { total: 60.0 }), true);
assert.equal(gate(before, { total: 50.0 }), false);
assert.equal(gate(before, { total: 49.99 }), false);
assert.equal(gate(before, { total: 60.0, errors: 1 }), false);
assert.equal(gate(before, { total: 60.0, errors: 0.1 }), false);
assert.equal(gate(before, { total: 60.0, errors: ["honesty violation"] }), false);
assert.equal(gate(before, { total: 60.0, errors: true }), false);
assert.equal(gate(before, { total: 60.0, errors: -1 }), true);
assert.equal(gate({}, { total: 60.0 }), false);
assert.equal(gate(before, {}), false);
assert.equal(gate(before, { total: "60" }), false);
assert.equal(gate(before, { total: null }), false);
assert.equal(gate(before, { total: Infinity }), false);
assert.equal(gate({ total: NaN }, { total: 60.0 }), false);

const axesBefore = { axes: { honesty: 80, docs: 70 }, total: 50.0 };
assert.equal(
  gate(axesBefore, { axes: { honesty: 80, docs: 70 }, total: 55.0 }),
  true,
  "unchanged axes with higher total are promotable"
);
assert.equal(
  gate(axesBefore, { axes: { honesty: 80, docs: 70.5 }, total: 55.0 }),
  true,
  "improving axes with higher total are promotable"
);
assert.equal(
  gate(axesBefore, { axes: { honesty: 79.999, docs: 71 }, total: 55.0 }),
  false,
  "axis regression must block even when total rises"
);
assert.equal(
  gate(axesBefore, { axes: { honesty: 80 }, total: 55.0 }),
  false,
  "missing candidate axis must block"
);

// --- Actual dataset loaded via env paths ----------------------------------
const manifest = JSON.parse(fs.readFileSync(process.env.MANIFEST_PATH, "utf8"));
const taxonomy = JSON.parse(fs.readFileSync(process.env.TAXONOMY_PATH, "utf8"));
const runPaths = JSON.parse(process.env.RUN_PATHS);
const runs = runPaths.map((path) => JSON.parse(fs.readFileSync(path, "utf8")));
assert.equal(
  runs.length,
  Array.isArray(manifest.runs) ? manifest.runs.length : runs.length,
  "loaded run count must match manifest.runs"
);

const hasStandardMetrics = (run) =>
  Boolean(
    run &&
      run.standard_metrics &&
      typeof run.standard_metrics === "object" &&
      !Array.isArray(run.standard_metrics)
  );
const smRuns = runs.filter(hasStandardMetrics);
const taxonomyEntries = Object.entries(taxonomy.categories || {});
let totalVariants = 0;
let variantsCovered = 0;
let categoriesCovered = 0;
for (const [categorySlug, meta] of taxonomyEntries) {
  const variantSlugs = Object.keys(meta?.variants || {});
  totalVariants += variantSlugs.length;
  if (runs.some((run) => run.category === categorySlug)) {
    categoriesCovered += 1;
  }
  for (const variantSlug of variantSlugs) {
    if (
      runs.some(
        (run) =>
          run.category === categorySlug &&
          run.category_variant === variantSlug
      )
    ) {
      variantsCovered += 1;
    }
  }
}
const actualReport = reportModule.buildReport(runs, taxonomy, manifest);
assert.deepEqual(actualReport.dataset, {
  runs: runs.length,
  categories: taxonomyEntries.length,
  variants: totalVariants,
  variants_covered: variantsCovered,
  coverage: {
    variants_covered: variantsCovered,
    variants_total: totalVariants,
    categories_covered: categoriesCovered,
    categories_total: taxonomyEntries.length,
    runs_with_standard_metrics: smRuns.length,
  },
});
assertNoProviderTokens(actualReport, "actual report");
assert.deepEqual(
  reportModule.buildReport(runs, taxonomy, manifest),
  actualReport,
  "actual buildReport must be deterministic"
);

const STATUS_KEYS = ["closed", "live", "announced"];
const derivedStatus = { closed: 0, live: 0, announced: 0 };
let missingStatus = 0;
for (const run of runs) {
  const sm = hasStandardMetrics(run) ? run.standard_metrics : null;
  const status = sm ? sm.status : run.status;
  if (STATUS_KEYS.includes(status)) derivedStatus[status] += 1;
  else missingStatus += 1;
}
for (const key of STATUS_KEYS) {
  assert.equal(actualReport.status_counts[key], derivedStatus[key], `status ${key}`);
}
if (missingStatus > 0) {
  assert.equal(actualReport.status_counts.missing, missingStatus);
} else {
  assert.equal(Object.hasOwn(actualReport.status_counts, "missing"), false);
}
assert.equal(
  Object.values(actualReport.status_counts).reduce((sum, value) => sum + value, 0),
  runs.length,
  "status counts must sum to runs"
);

const budgetClasses = actualReport.budget_classes;
assert.equal(typeof budgetClasses.cost_basis, "object");
assert.deepEqual(Object.keys(budgetClasses.cost_basis).sort(), [
  "free-tier",
  "paid-plan-price-unknown",
  "prepaid-subscription-fee",
  "usd-api-cap",
]);
for (const [key, value] of Object.entries(budgetClasses.cost_basis)) {
  assert.ok(
    Number.isInteger(value) && value >= 0,
    `cost_basis ${key} must be a non-negative integer`
  );
}
assert.equal(
  Object.values(budgetClasses.cost_basis).reduce((sum, value) => sum + value, 0),
  smRuns.length,
  "cost_basis counts must sum to runs with standard_metrics"
);
const budgetSum =
  budgetClasses.null +
  budgetClasses.zero +
  budgetClasses.positive +
  (budgetClasses.negative || 0);
assert.equal(budgetSum, runs.length, "budget classes must sum to runs");

const qualification = actualReport.qualification;
for (const key of [
  "platform_granted",
  "legacy_pre_grant",
  "self_paid",
  "none",
  "gifted",
  "invalid",
]) {
  assert.ok(
    Number.isInteger(qualification[key]) && qualification[key] >= 0,
    `qualification ${key} must be a non-negative integer`
  );
}
assert.equal(
  qualification.platform_granted +
    qualification.legacy_pre_grant +
    qualification.invalid,
  runs.length,
  "qualification tiers must partition runs"
);
const rawSources = { "self-paid": 0, none: 0, gifted: 0 };
for (const run of runs) {
  const sm = hasStandardMetrics(run) ? run.standard_metrics : null;
  if (sm && Object.hasOwn(rawSources, sm.subscription_grant_source)) {
    rawSources[sm.subscription_grant_source] += 1;
  }
}
assert.equal(qualification.self_paid, rawSources["self-paid"]);
assert.equal(qualification.none, rawSources.none);
assert.equal(qualification.gifted, rawSources.gifted);

const expectedCeiling =
  manifest.limits && manifest.limits.api_run_ceiling_usd !== undefined
    ? manifest.limits.api_run_ceiling_usd
    : null;
assert.equal(actualReport.api_ceiling.ceiling_usd, expectedCeiling);
for (const key of ["within", "legacy_over", "over_unflagged"]) {
  assert.ok(
    Number.isInteger(actualReport.api_ceiling[key]) &&
      actualReport.api_ceiling[key] >= 0,
    `api_ceiling ${key} must be a non-negative integer`
  );
}
const apiRuns = runs.filter(
  (run) =>
    hasStandardMetrics(run) && run.standard_metrics.cost_basis === "usd-api-cap"
).length;
assert.ok(
  actualReport.api_ceiling.within +
    actualReport.api_ceiling.legacy_over +
    actualReport.api_ceiling.over_unflagged <=
    apiRuns,
  "api ceiling buckets cannot exceed usd-api-cap runs"
);

const valueKinds = actualReport.value_kinds;
assert.deepEqual(Object.keys(valueKinds).sort(), [
  "expected-claim",
  "extrapolated-savings",
  "measured-savings",
  "null",
]);
for (const [key, value] of Object.entries(valueKinds)) {
  assert.ok(
    Number.isInteger(value) && value >= 0,
    `value_kinds ${key} must be a non-negative integer`
  );
}
assert.equal(
  Object.values(valueKinds).reduce((sum, value) => sum + value, 0),
  runs.length,
  "value kinds must sum to runs"
);

const coverage = actualReport.standard_metrics_null_coverage;
assert.deepEqual(Object.keys(coverage), EXPECTED_FIELDS);
const nonNullableFields = new Set([
  "cost_basis",
  "mode",
  "parallelization",
  "subscription_granted",
  "subscription_grant_source",
  "status",
]);
for (const field of EXPECTED_FIELDS) {
  const count = coverage[field];
  assert.ok(
    Number.isInteger(count) && count >= 0 && count <= runs.length,
    `coverage ${field}=${count} must be within 0..runs`
  );
  assert.ok(count <= smRuns.length, `coverage ${field} cannot exceed sm runs`);
  if (nonNullableFields.has(field)) {
    assert.equal(
      count,
      smRuns.length,
      `non-nullable field ${field} must count every standard_metrics block`
    );
  }
}

const actualCategories = actualReport.category_counts;
for (const [categorySlug, meta] of taxonomyEntries) {
  assert.ok(
    Object.hasOwn(actualCategories, categorySlug),
    `category_counts must represent taxonomy category ${categorySlug}`
  );
  const entry = actualCategories[categorySlug];
  assert.equal(entry.label, meta?.label ?? categorySlug);
  assert.ok(Number.isInteger(entry.count) && entry.count >= 0);
  const variantTotal = Object.values(entry.variants || {}).reduce(
    (sum, value) => sum + value,
    0
  );
  assert.equal(
    variantTotal,
    entry.count,
    `variant counts must sum to category count for ${categorySlug}`
  );
  for (const variantSlug of Object.keys(meta?.variants || {})) {
    assert.ok(
      Object.hasOwn(entry.variants || {}, variantSlug),
      `category_counts must represent ${categorySlug}/${variantSlug}`
    );
    assert.ok(
      Number.isInteger(entry.variants[variantSlug]) &&
        entry.variants[variantSlug] >= 0
    );
  }
}
assert.equal(
  Object.values(actualCategories).reduce((sum, entry) => sum + entry.count, 0),
  runs.length,
  "category counts must sum to runs"
);

const comparability = actualReport.comparability;
assert.equal(comparability.flat_cross_category_ranking, false);
assert.ok(
  typeof comparability.note === "string" &&
    comparability.note.includes("no flat cross-category ranking"),
  comparability.note
);
for (const [categorySlug, meta] of taxonomyEntries) {
  assert.ok(
    Object.hasOwn(comparability.categories, categorySlug),
    `comparability must represent taxonomy category ${categorySlug}`
  );
  const entry = comparability.categories[categorySlug];
  const expected = actualCategories[categorySlug];
  assert.equal(entry.label, meta?.label ?? categorySlug);
  assert.equal(entry.count, expected.count);
  assert.equal(
    entry.variants_with_runs,
    Object.values(entry.variants || {}).filter((count) => count > 0).length
  );
  if (entry.count === 0) {
    assert.equal(
      entry.note,
      `No runs yet in ${entry.label}; nothing to compare.`
    );
  } else if (entry.variants_with_runs <= 1) {
    assert.equal(
      entry.note,
      `Compare runs only within ${entry.label} (${entry.count} run(s), ${entry.variants_with_runs} variant(s) with runs); do not rank against other categories.`
    );
  } else {
    assert.equal(
      entry.note,
      `Compare runs only within ${entry.label} (${entry.count} run(s) across ${entry.variants_with_runs} variants with runs); variants are not interchangeable, and no cross-category ranking is valid.`
    );
  }
}

const actualScore = reportModule.scoreDataset(
  runs,
  taxonomy,
  manifest,
  reportModule.DEFAULT_WEIGHTS
);
assertScoreShape(actualScore, "actual dataset score");
assert.deepEqual(
  actualScore.axes,
  {
    honesty: 100,
    completeness: 75.58,
    consistency: 100,
    compatibility: 85,
    ux: 100,
    tests: 88.89,
    docs: 75,
  },
  "dataset rubric axes invariant"
);
assert.equal(actualScore.total, 90.75, "dataset rubric total invariant");
assert.equal(
  actualScore.total,
  expectedTotal(actualScore.axes, reportModule.DEFAULT_WEIGHTS),
  "total must equal rounded weighted average under default weights"
);
assert.deepEqual(
  reportModule.scoreDataset(runs, taxonomy, manifest),
  actualScore,
  "omitted weights default to DEFAULT_WEIGHTS"
);
assert.deepEqual(
  reportModule.scoreDataset(runs, taxonomy, manifest, null),
  actualScore,
  "null weights default to DEFAULT_WEIGHTS"
);
assert.deepEqual(
  reportModule.scoreDataset(runs, taxonomy, manifest),
  reportModule.scoreDataset(runs, taxonomy, manifest),
  "scoreDataset must be deterministic"
);
const scaledWeights = Object.fromEntries(
  AXIS_NAMES.map((axis) => [axis, reportModule.DEFAULT_WEIGHTS[axis] * 2])
);
const scaledScore = reportModule.scoreDataset(
  runs,
  taxonomy,
  manifest,
  scaledWeights
);
assert.equal(scaledScore.total, actualScore.total, "scaling weights must normalize");
assert.deepEqual(scaledScore.axes, actualScore.axes);
const customWeights = { honesty: 1, docs: 3 };
const customScore = reportModule.scoreDataset(
  runs,
  taxonomy,
  manifest,
  customWeights
);
assert.deepEqual(customScore.axes, actualScore.axes);
assert.equal(
  customScore.total,
  expectedTotal(actualScore.axes, customWeights),
  "custom weights must normalize over positive finite weights"
);
const messyWeights = {
  honesty: 0,
  completeness: -5,
  consistency: NaN,
  compatibility: Infinity,
  ux: 2,
  tests: "3",
};
const messyScore = reportModule.scoreDataset(
  runs,
  taxonomy,
  manifest,
  messyWeights
);
assert.equal(
  messyScore.total,
  expectedTotal(actualScore.axes, { ux: 2 }),
  "non-positive or non-finite weights must be ignored"
);
assert.equal(
  reportModule.scoreDataset(runs, taxonomy, manifest, {}).total,
  0,
  "empty weights must yield total 0"
);
assert.equal(
  reportModule.scoreDataset(runs, taxonomy, manifest, {
    honesty: 0,
    completeness: 0,
    consistency: 0,
    compatibility: 0,
    ux: 0,
    tests: 0,
    docs: 0,
  }).total,
  0,
  "non-positive weight sum must yield total 0"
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
        self.assertEqual(self.parser.board_headers, BOARD_HEADERS)

    def test_required_dom_ids_and_aria_attributes(self):
        required_ids = {
            "board-filters",
            "board-category-chips",
            "board-variant-chips",
            "board-status-chips",
            "board-qualification-chips",
            "board-filter-status",
            "board-empty",
            "board-archive-notice",
            "data-warning",
            "taxonomy",
            "taxonomy-body",
            "metrics-report",
            "metrics-report-body",
            "rubric",
            "rubric-body",
        }
        missing = required_ids - set(self.parser.ids)
        self.assertFalse(missing, f"missing ids: {sorted(missing)}")
        for chip_group, label in (
            ("board-category-chips", None),
            ("board-variant-chips", None),
            ("board-status-chips", "Filter by status"),
            ("board-qualification-chips", "Filter by qualification"),
        ):
            self.assertEqual(
                self.parser.ids[chip_group].get("role"), "group", chip_group
            )
            if label is not None:
                self.assertEqual(
                    self.parser.ids[chip_group].get("aria-label"),
                    label,
                    chip_group,
                )
        self.assertEqual(
            self.parser.ids["board-filter-status"].get("aria-live"), "polite"
        )
        self.assertIn("hidden", self.parser.ids["board-archive-notice"])
        self.assertEqual(
            self.parser.ids["board-archive-notice"].get("role"), "status"
        )
        self.assertIn("hidden", self.parser.ids["data-warning"])
        self.assertEqual(self.parser.ids["data-warning"].get("role"), "alert")
        self.assertRegex(self.html, r"""href=["']#metrics-report["']""")
        self.assertRegex(self.html, r"""href=["']#rubric["']""")

    def test_no_stale_copy_in_index(self):
        self.assertNotIn("Eight runs", self.html)
        self.assertNotIn("$4,519 API @ close", self.html)

    def test_main_js_imports_board_and_standard_fields(self):
        self.assertRegex(
            self.main_js,
            r"""from\s+["'][^"']*board\.js["']|import\s*\(\s*["'][^"']*board\.js["']""",
        )
        self.assertNotRegex(
            self.main_js,
            r"""from\s+["'][^"']*report\.js["']""",
            "report.js must be loaded dynamically so failures degrade visibly",
        )
        self.assertNotRegex(
            self.main_js,
            r"""from\s+["'][^"']*report-ui\.js["']""",
            "report-ui.js must be loaded dynamically so failures degrade visibly",
        )
        self.assertRegex(
            self.main_js,
            r"""import\s*\(\s*["'][^"']*report\.js["']""",
            "main.js must dynamically import report.js",
        )
        self.assertRegex(
            self.main_js,
            r"""import\s*\(\s*["'][^"']*report-ui\.js["']""",
            "main.js must dynamically import report-ui.js",
        )
        self.assertIn("standard_metrics", self.main_js)
        self.assertIn("category_variant", self.main_js)
        self.assertIn("taxonomy", self.main_js + self.board_js)
        self.assertIn("board-variant", self.main_js + self.board_js)
        for symbol in (
            "buildReport",
            "scoreDataset",
            "DEFAULT_WEIGHTS",
            "renderReportPanel",
            "renderRubricPanel",
        ):
            self.assertIn(symbol, self.main_js)

    def test_node_syntax_check(self):
        node = find_node()
        self.assertIsNotNone(node, "node executable not found")
        paths = sorted(
            set(SPEEDRUN.glob("*.js"))
            | {
                MAIN_JS,
                BOARD_JS,
                REPORT_JS,
                REPORT_UI_JS,
                METRICS_GLOSSARY_JS,
            }
        )
        for path in paths:
            self.assertTrue(path.is_file(), f"missing JS module: {path}")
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

    def test_report_js_pure_harness(self):
        node = find_node()
        self.assertIsNotNone(node, "node executable not found")
        manifest = load_json(MANIFEST_PATH)
        runs = [
            load_json(resolve_dataset_path(DATA, rel))
            for rel in manifest["runs"]
        ]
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
                "PROVIDER_TOKENS": json.dumps(
                    sorted(provider_lint_tokens(runs))
                ),
            },
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"report.js harness checks failed:\n{proc.stdout}\n{proc.stderr}",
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

        self.assertEqual(len(parser.status_chips), 1 + len(STATUSES))
        self.assertEqual(len(parser.qualification_chips), 3)
        for chip in parser.status_chips + parser.qualification_chips:
            attrs = chip["attrs"]
            self.assertIn("aria-pressed", attrs)
            self.assertIn(attrs.get("aria-pressed"), {"true", "false"})
            self.assertIn("filter-chip", (attrs.get("class") or "").split())
        status_texts = [
            normalize_ws(" ".join(chip["text"])).lower()
            for chip in parser.status_chips
        ]
        self.assertTrue(any("all" in text for text in status_texts), status_texts)
        for label in ("closed", "live", "announced"):
            self.assertTrue(
                any(label in text for text in status_texts),
                f"missing status chip {label}: {status_texts}",
            )
        qualification_texts = [
            normalize_ws(" ".join(chip["text"])).lower()
            for chip in parser.qualification_chips
        ]
        self.assertTrue(
            any("all" in text for text in qualification_texts),
            qualification_texts,
        )
        self.assertTrue(
            any(re.search(r"platform[\s-]?granted", text) for text in qualification_texts),
            qualification_texts,
        )
        self.assertTrue(
            any(
                re.search(r"legacy[\s-]?pre[\s-]?grant", text)
                for text in qualification_texts
            ),
            qualification_texts,
        )
        platform_chip = next(
            text
            for text in qualification_texts
            if re.search(r"platform[\s-]?granted", text)
        )
        self.assertRegex(platform_chip, r"\b0\b")
        self.assertEqual(
            sum(
                1
                for chip in parser.status_chips
                if chip["attrs"].get("aria-pressed") == "true"
            ),
            1,
        )
        self.assertEqual(
            sum(
                1
                for chip in parser.qualification_chips
                if chip["attrs"].get("aria-pressed") == "true"
            ),
            1,
        )

        self.assertIn("board-archive-notice", parser.ids)
        self.assertIn("hidden", parser.ids["board-archive-notice"])
        self.assertIn("data-warning", parser.ids)
        self.assertIn("hidden", parser.ids["data-warning"])

        self.assertEqual(len(parser.board_quals), len(self.runs))
        quals_by_row = {item["row_id"]: item for item in parser.board_quals}
        self.assertEqual(set(quals_by_row), set(self.runs_by_id))
        for run_id, item in quals_by_row.items():
            run = self.runs_by_id[run_id]
            expected = (
                "legacy-pre-grant"
                if run.get("legacy_pre_grant_rule") is True
                else "platform-granted"
            )
            attrs = item["attrs"]
            self.assertIn("board-qual", (attrs.get("class") or "").split())
            self.assertEqual(attrs.get("data-qualification"), expected, run_id)
            self.assertNotIn("hidden", attrs)
            text = normalize_ws(" ".join(item["text"])).lower()
            if expected == "legacy-pre-grant":
                self.assertRegex(text, r"legacy[\s-]?pre[\s-]?grant", run_id)
            else:
                self.assertRegex(text, r"platform[\s-]?granted", run_id)

        self.assertEqual(len(parser.run_sources), len(self.runs))
        sources_by_row = {item["row_id"]: item for item in parser.run_sources}
        self.assertEqual(set(sources_by_row), set(self.runs_by_id))
        for run_id, item in sources_by_row.items():
            attrs = item["attrs"]
            self.assertIn("run-source", (attrs.get("class") or "").split())
            self.assertEqual(
                normalize_ws(" ".join(item["text"])), "JSON", run_id
            )
            href = attrs.get("href") or ""
            self.assertNotEqual(href, "#", run_id)
            self.assertTrue(href.endswith(".json"), (run_id, href))

        self.assertIn("metrics-report", parser.ids)
        self.assertIn("metrics-report-body", parser.ids)
        self.assertIn("metrics-glossary", parser.ids)
        self.assertIn("rubric", parser.ids)
        self.assertIn("rubric-body", parser.ids)
        self.assertEqual(len(parser.glossary_rows), len(STANDARD_FIELD_ORDER))
        self.assertEqual(
            {row.get("data-field") for row in parser.glossary_rows},
            STANDARD_FIELDS,
        )
        expected_bars = len(STANDARD_FIELD_ORDER) + len(AXIS_ORDER)
        self.assertEqual(len(parser.progressbars), expected_bars)
        self.assertEqual(len(parser.coverage_bars), len(STANDARD_FIELD_ORDER))
        self.assertEqual(len(parser.rubric_bars), len(AXIS_ORDER))
        for bar in parser.progressbars:
            self.assertEqual(bar.get("role"), "progressbar")
            self.assertTrue(bar.get("aria-label"), bar)
            self.assertEqual(bar.get("aria-valuemin"), "0", bar)
            self.assertIn("aria-valuemax", bar)
            self.assertIn("aria-valuenow", bar)
            self.assertTrue(bar.get("aria-valuetext"), bar)
            self.assertNotEqual(bar.get("aria-hidden"), "true", bar)
        for row, bar in zip(parser.coverage_rows, parser.coverage_bars):
            self.assertEqual(bar.get("role"), "progressbar")
            self.assertEqual(bar.get("aria-valuemax"), str(len(self.runs)), row)
            self.assertEqual(
                bar.get("aria-valuenow"), row.get("data-count"), (row, bar)
            )
            self.assertRegex(
                bar.get("aria-valuetext", ""),
                rf"^{re.escape(str(row.get('data-count')))} of {len(self.runs)} \(",
            )
        for row, bar in zip(parser.rubric_axes, parser.rubric_bars):
            self.assertEqual(bar.get("role"), "progressbar")
            self.assertEqual(bar.get("aria-valuemax"), "100", row)
            self.assertTrue(bar.get("aria-valuenow"))
            self.assertTrue(bar.get("aria-valuetext"))

        report_text = normalize_ws(" ".join(parser.report_text))
        report_lower = report_text.lower()
        self.assertIn("standard metrics coverage", report_lower)
        self.assertIn("comparability", report_lower)
        self.assertEqual(len(parser.coverage_rows), len(STANDARD_FIELD_ORDER))
        self.assertEqual(
            [row.get("data-field") for row in parser.coverage_rows],
            STANDARD_FIELD_ORDER,
        )
        for row in parser.coverage_rows:
            self.assertIn("data-count", row)
            count = int(row["data-count"])
            self.assertGreaterEqual(count, 0)
            self.assertLessEqual(count, len(self.runs))
        self.assertEqual(len(parser.qualification_tiers), 6)
        tier_texts = [
            normalize_ws(" ".join(item["text"])).lower()
            for item in parser.qualification_tiers
        ]
        tier_patterns = {
            "platform_granted": r"platform",
            "legacy_pre_grant": r"legacy",
            "self_paid": r"self[\s-]?paid",
            "none": r"\bnone\b",
            "gifted": r"gifted",
            "invalid": r"invalid",
        }
        expected_tiers = qualification_tier_counts(self.runs)
        for tier, pattern in tier_patterns.items():
            matching = [text for text in tier_texts if re.search(pattern, text)]
            self.assertTrue(matching, f"missing qualification tier {tier}: {tier_texts}")
            expected_count = expected_tiers[tier]
            self.assertTrue(
                any(
                    str(expected_count) in re.findall(r"\d+", text)
                    for text in matching
                ),
                f"qualification tier {tier} count {expected_count} not found in {matching}",
            )
        ceiling = self.manifest.get("limits", {}).get("api_run_ceiling_usd")
        self.assertTrue(is_number(ceiling))
        ceiling_label = (
            f"${int(ceiling)}"
            if float(ceiling).is_integer()
            else f"${ceiling}"
        )
        self.assertIn(ceiling_label, report_text)
        self.assertIn("ceiling", report_lower)
        self.assertIn("legacy", report_lower)
        self.assertIn("no flat cross-category ranking", report_lower)
        self.assertIn("metric definitions", report_lower)

        rubric_text = normalize_ws(" ".join(parser.rubric_text))
        rubric_lower = rubric_text.lower()
        self.assertEqual(len(parser.rubric_axes), len(AXIS_ORDER))
        self.assertEqual(
            [row.get("data-axis") for row in parser.rubric_axes],
            AXIS_ORDER,
        )
        axis_scores: dict[str, float] = {}
        for row in parser.rubric_axes:
            self.assertIn("data-score", row)
            score = float(row["data-score"])
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)
            axis_scores[row["data-axis"]] = score
        self.assertIsNotNone(parser.rubric_total)
        total = float(parser.rubric_total)
        self.assertGreaterEqual(total, 0)
        self.assertLessEqual(total, 100)
        self.assertAlmostEqual(
            total, weighted_total(axis_scores, DEFAULT_WEIGHTS), delta=0.011
        )
        self.assertIn("recursive improvement gate", rubric_lower)
        self.assertIn("39.2", rubric_text)
        self.assertRegex(rubric_text, r"/\s*100")
        for label in ("Honesty", "Completeness", "Consistency", "Compatibility", "UX", "Tests", "Docs"):
            self.assertIn(label, rubric_text)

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
        variant_counts = Counter(
            (run.get("category"), run.get("category_variant"))
            for run in self.runs
        )
        taxonomy_variants_by_slug = {
            row.get("data-variant"): row for row in parser.taxonomy_variants
        }
        self.assertTrue(parser.taxonomy_variants)
        for category_slug, meta in self.taxonomy["categories"].items():
            self.assertIn(
                meta.get("label") or category_slug,
                taxonomy_text,
                f"missing category label {category_slug}",
            )
            for variant_slug, vmeta in (meta.get("variants") or {}).items():
                row = taxonomy_variants_by_slug.get(variant_slug)
                self.assertIsNotNone(
                    row,
                    f"missing taxonomy variant row {category_slug}/{variant_slug}",
                )
                self.assertEqual(
                    row.get("data-variant-status"), vmeta.get("status")
                )
                expected_count = variant_counts.get(
                    (category_slug, variant_slug), 0
                )
                self.assertEqual(
                    row.get("data-variant-count"), str(expected_count)
                )
                if vmeta.get("status") == "active":
                    label = vmeta.get("label") or variant_slug
                    self.assertIn(label, taxonomy_text)
                    self.assertRegex(
                        lower_taxonomy,
                        rf"\b{expected_count}\s+run",
                        f"missing run count for {category_slug}/{variant_slug}",
                    )

        deep_parser = self._parse_dom(
            self.base_url
            + "#board?category=fleet&variant=quota-fleet"
            + "&status=closed&qualification=legacy-pre-grant"
        )
        self.assertEqual(len(deep_parser.rows), len(self.runs))
        expected_visible = {
            run["id"]
            for run in self.runs
            if run.get("category") == "fleet"
            and run.get("category_variant") == "quota-fleet"
            and run.get("status") == "closed"
            and (
                "legacy-pre-grant"
                if run.get("legacy_pre_grant_rule") is True
                else "platform-granted"
            )
            == "legacy-pre-grant"
        }
        self.assertTrue(expected_visible)
        self.assertLess(len(expected_visible), len(self.runs))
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

        empty_parser = self._parse_dom(
            self.base_url + "#board?status=live&qualification=platform-granted"
        )
        self.assertEqual(len(empty_parser.rows), len(self.runs))
        self.assertEqual(
            {
                row["attrs"]["data-run-id"]
                for row in empty_parser.rows
                if not row["hidden"]
            },
            set(),
            "status and qualification filters must apply together",
        )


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
        self.assertIn("report.js", text)
        self.assertIn("report-ui.js", text)
        self.assertIn("metrics-report", text)
        self.assertIn("#rubric", text)
        self.assertIn("20/15/15/15/15/12/8", text)
        self.assertIn("90.75", text)
        self.assertIn("39.2", text)
        self.assertIn("buildReport", text)
        self.assertIn("scoreDataset", text)
        self.assertIn("gateCandidate", text)
        self.assertIn("flat cross-category ranking", lower)
        self.assertIn("recursive-improvement gate", lower)

    def test_metrics_doc_documents_report_rubric_and_gate(self):
        text = METRICS_DOC.read_text(encoding="utf-8")
        lower = text.lower()
        self.assertIn(
            "## 7. Standard metrics report, comparability & quality rubric (UI)",
            text,
        )
        for token in (
            "metrics-report",
            "metrics-report-body",
            "rubric",
            "rubric-body",
            "report.js",
            "report-ui.js",
            "buildReport",
            "scoreDataset",
            "gateCandidate",
            "STANDARD_METRIC_FIELDS",
            "METRIC_FIELD_LABELS",
            "DEFAULT_WEIGHTS",
            "AXIS_LABELS",
            "AXIS_DESCRIPTIONS",
        ):
            self.assertIn(token, text)
        for axis, weight in DEFAULT_WEIGHTS.items():
            self.assertIn(f"{axis}: {weight}", text)
        self.assertIn("39.2", text)
        self.assertIn("90.75", text)
        self.assertIn("flat_cross_category_ranking", text)
        self.assertIn("no flat cross-category ranking", lower)
        self.assertIn("strict", lower)
        self.assertIn("blocking", lower)
        self.assertIn("data-variant-count", text)
        self.assertIn("taxonomy-badge", text)
        self.assertIn("proposed", lower)
        self.assertIn("deprecated", lower)
        self.assertIn("speedrun-reference", text)

    def test_axes_doc_documents_round_2_report_rubric(self):
        text = AXES_DOC.read_text(encoding="utf-8")
        lower = text.lower()
        self.assertIn("Round 2", text)
        self.assertIn("report.js", text)
        self.assertIn("rubric", lower)
        self.assertIn("20/15/15/15/15/12/8", text)
        self.assertIn("39.2", text)
        self.assertIn("90.75", text)
        self.assertIn("gate", lower)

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
        self.assertIn("report.js", section)
        self.assertIn("report-ui.js", section)
        self.assertIn("metrics-report", section)
        self.assertIn("#rubric", section)
        self.assertIn("20/15/15/15/15/12/8", section)
        self.assertIn("39.2", section)
        self.assertIn("90.75", section)
        self.assertIn("rubric", lower)
        self.assertIn("gate", lower)
        self.assertIn("proposed", lower)
        self.assertIn("deprecated", lower)

    def test_ci_workflows_run_board_tests(self):
        command = "python3 -m unittest discover -s tests -p 'test_speedrun*.py' -v"
        pages = PAGES_WORKFLOW.read_text(encoding="utf-8")
        validate = VALIDATE_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(command, validate)
        self.assertNotIn(
            "python3 -m unittest -v tests.test_speedrun_board", validate
        )
        self.assertLess(
            pages.index("uses: ./.github/workflows/validate.yml"),
            pages.index("needs: validate"),
        )
        self.assertLess(
            pages.index("needs: validate"),
            pages.index("upload-pages-artifact"),
            "pages workflow must run speedrun tests before upload artifact",
        )


if __name__ == "__main__":
    unittest.main()
