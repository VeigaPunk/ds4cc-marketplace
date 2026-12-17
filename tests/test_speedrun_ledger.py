"""Contract tests for the Token Speedrun improvement ledger and validator."""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"
DATA = SPEEDRUN / "data"
LEDGER = DATA / "improvement-ledger.jsonl"
SCRIPT = SPEEDRUN / "scripts" / "validate_ledger.py"
TAXONOMY = DATA / "categories.json"

SPEC = importlib.util.spec_from_file_location("validate_ledger", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(VALIDATOR)

AXES = VALIDATOR.AXES
WEIGHTS = VALIDATOR.DEFAULT_WEIGHTS


def load_entries() -> list[dict]:
    entries, errors = VALIDATOR.parse_ledger_text(LEDGER.read_text(encoding="utf-8"))
    if errors:
        raise AssertionError(f"seed ledger parse errors: {errors}")
    return entries


def write_entries(entries: list[dict]) -> Path:
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".jsonl", encoding="utf-8", delete=False
    )
    with handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return Path(handle.name)


class LedgerSeedTests(unittest.TestCase):
    def test_seed_file_shape(self):
        text = LEDGER.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(text.endswith("\n"))
        self.assertFalse(text.startswith("\ufeff"))
        self.assertTrue(all(line.strip() for line in lines))

    def test_seed_entries_validate_against_live_score(self):
        entries = load_entries()
        self.assertEqual([entry["seq"] for entry in entries], [1, 2])
        self.assertEqual(entries[0]["decision"], "baseline")
        self.assertIsNone(entries[0]["axes"])
        self.assertEqual(entries[0]["total"], 39.2)
        self.assertEqual(entries[1]["decision"], "promote")
        self.assertEqual(entries[1]["total"], 90.75)
        self.assertEqual(entries[1]["commit"], "5fa1da6")
        self.assertEqual(entries[1]["errors"], [])
        self.assertEqual(
            entries[1]["axes"],
            {
                "honesty": 100,
                "completeness": 75.58,
                "consistency": 100,
                "compatibility": 85,
                "ux": 100,
                "tests": 88.89,
                "docs": 75,
            },
        )
        self.assertEqual(entries[0]["weights"], WEIGHTS)
        self.assertEqual(entries[1]["weights"], WEIGHTS)
        node = VALIDATOR.find_node()
        self.assertIsNotNone(
            node,
            "node executable not found in PATH or fnm default alias",
        )
        live = VALIDATOR.load_live_score(DATA, TAXONOMY, node=node)
        self.assertEqual(live["total"], 90.75)
        self.assertEqual(live["axes"], entries[1]["axes"])
        self.assertEqual(VALIDATOR.validate_entries(entries, live), [])

    def test_cli_validates_real_ledger(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--ledger",
                str(LEDGER),
                "--base",
                str(DATA),
                "--taxonomy",
                str(TAXONOMY),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["entries"], 2)
        self.assertEqual(payload["latest"]["total"], 90.75)
        self.assertEqual(payload["live"]["total"], 90.75)
        self.assertEqual(payload["errors"], [])


class LedgerMutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = load_entries()
        node = VALIDATOR.find_node()
        if node is None:
            raise unittest.SkipTest("node executable not found")
        cls.live = VALIDATOR.load_live_score(DATA, TAXONOMY, node=node)

    def assert_rejected(self, entries: list[dict], *needles: str):
        errors = VALIDATOR.validate_entries(entries, self.live)
        self.assertTrue(errors, f"expected errors, got none for {entries}")
        joined = "\n".join(errors).lower()
        for needle in needles:
            self.assertIn(needle.lower(), joined, errors)
        return errors

    def test_rejects_wrong_seq(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["seq"] = 3
        self.assert_rejected(entries, "seq")

    def test_rejects_duplicate_candidate(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["candidate"] = entries[0]["candidate"]
        self.assert_rejected(entries, "duplicate candidate")

    def test_rejects_baseline_with_non_null_axes(self):
        entries = copy.deepcopy(self.entries)
        entries[0]["axes"] = copy.deepcopy(entries[1]["axes"])
        self.assert_rejected(entries, "baseline axes must be null")

    def test_rejects_regressing_total(self):
        entries = copy.deepcopy(self.entries)
        entries[0]["total"] = 95.0
        self.assert_rejected(entries, "strictly increase")

    def test_rejects_blocking_errors(self):
        for bad_errors in (["schema"], 1, True, 0.5):
            entries = copy.deepcopy(self.entries)
            entries[1]["errors"] = bad_errors
            self.assert_rejected(entries, "errors must not be blocking")

    def test_accepts_non_blocking_errors(self):
        for ok_errors in ([], 0, False, None):
            entries = copy.deepcopy(self.entries)
            entries[1]["errors"] = ok_errors
            self.assertEqual(VALIDATOR.validate_entries(entries, self.live), [])

    def test_rejects_stale_last_score(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["axes"]["docs"] = 90
        entries[1]["total"] = 91.95
        errors = self.assert_rejected(entries, "live score", "does not match")
        self.assertTrue(errors)
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "stale.jsonl"
            stale.write_text(
                "\n".join(json.dumps(entry) for entry in entries) + "\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--ledger",
                    str(stale),
                    "--base",
                    str(DATA),
                    "--taxonomy",
                    str(TAXONOMY),
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertFalse(payload["ok"])
            self.assertTrue(
                any("live score" in error for error in payload["errors"]),
                payload["errors"],
            )

    def test_rejects_axes_total_mismatch(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["total"] = 90.76
        self.assert_rejected(entries, "does not match weighted")

    def test_rejects_weights_not_summing_to_100(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["weights"]["docs"] = 9
        self.assert_rejected(entries, "weights must sum to 100")

    def test_rejects_missing_or_extra_axes(self):
        entries = copy.deepcopy(self.entries)
        del entries[1]["axes"]["docs"]
        self.assert_rejected(entries, "axes must have exactly the 7 axes")
        entries = copy.deepcopy(self.entries)
        entries[1]["axes"]["extra"] = 1
        self.assert_rejected(entries, "axes must have exactly the 7 axes")

    def test_rejects_axis_regression_even_when_total_rises(self):
        third = copy.deepcopy(self.entries[1])
        third["seq"] = 3
        third["candidate"] = "axis-regression"
        third["decision"] = "promote"
        third["date"] = "2026-12-17"
        third["axes"].update(
            completeness=100,
            compatibility=100,
            tests=100,
            docs=70,
        )
        third["total"] = 97.6
        entries = copy.deepcopy(self.entries) + [third]
        errors = VALIDATOR.validate_entries(entries)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("regressed", errors[0])
        self.assertIn("docs", errors[0])

    def test_matches_report_js_half_cent_rounding(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["axes"] = {
            "honesty": 97.63,
            "completeness": 34.36,
            "consistency": 65.15,
            "compatibility": 76.97,
            "ux": 41.5,
            "tests": 67.37,
            "docs": 59.72,
        }
        entries[1]["total"] = 65.08
        self.assertEqual(VALIDATOR.validate_entries(entries), [])
        entries[1]["total"] = 65.09
        errors = VALIDATOR.validate_entries(entries)
        self.assertTrue(any("weighted axes total" in error for error in errors), errors)

    def test_rejects_baseline_after_first_and_missing_promote_axes(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["decision"] = "baseline"
        self.assert_rejected(entries, "baseline decision is only allowed")
        entries = copy.deepcopy(self.entries)
        entries[1]["axes"] = None
        self.assert_rejected(entries, "axes are required")
        entries = copy.deepcopy(self.entries)
        del entries[0]["axes"]
        self.assert_rejected(entries, "missing axes")

    def test_rejects_bad_date_and_invalid_json(self):
        entries = copy.deepcopy(self.entries)
        entries[1]["date"] = "2026-02-30"
        self.assert_rejected(entries, "date must be a valid")
        parsed, errors = VALIDATOR.parse_ledger_text(
            LEDGER.read_text(encoding="utf-8") + "{not json}\n"
        )
        self.assertEqual(len(parsed), 2)
        self.assertTrue(any("invalid JSON" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
