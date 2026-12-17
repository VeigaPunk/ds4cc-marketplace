"""Tests for speedrun/scripts/speedrun_dev.py using temporary dataset copies."""

from __future__ import annotations

import json
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"

STANDARD_METRIC_FIELDS = [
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


class SpeedrunDevTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(
            SPEEDRUN,
            self.root / "speedrun",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        self.script = self.root / "speedrun" / "scripts" / "speedrun_dev.py"
        self.elsewhere = self.root / "elsewhere"
        self.elsewhere.mkdir()
        self.data = self.root / "speedrun" / "data"
        self.manifest_path = self.data / "manifest.json"
        self.taxonomy_path = self.data / "categories.json"
        self.validator = self.root / "speedrun" / "scripts" / "validate_board.py"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_dev(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.script), *args],
            cwd=str(self.elsewhere),
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def run_validator(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                str(self.validator),
                "--base",
                "speedrun/data",
                "--taxonomy",
                "speedrun/data/categories.json",
            ],
            cwd=str(self.root),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def read_taxonomy(self) -> dict:
        return json.loads(self.taxonomy_path.read_text(encoding="utf-8"))

    def read_manifest(self) -> dict:
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))


class CheckCommandTests(SpeedrunDevTestCase):
    @unittest.skipUnless(find_node(), "node executable not found")
    def test_check_no_tests_passes_and_prints_summary(self) -> None:
        tests_dir = self.root / "tests"
        tests_dir.mkdir()
        (tests_dir / "test_speedrun_fail.py").write_text(
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_fail(self):\n"
            "        self.fail('should be skipped by --no-tests')\n",
            encoding="utf-8",
        )
        proc = self.run_dev("check", "--no-tests")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("validate_board: PASS", proc.stdout)
        self.assertIn("orphan run scan: PASS", proc.stdout)
        self.assertIn("report.js summary: PASS", proc.stdout)
        self.assertIn("rubric total: 90.75", proc.stdout)
        self.assertIn("honesty=100", proc.stdout)
        self.assertIn("completeness=75.58", proc.stdout)
        self.assertIn("tests: SKIP (--no-tests)", proc.stdout)
        self.assertIn("check: PASS", proc.stdout)

    @unittest.skipUnless(find_node(), "node executable not found")
    def test_check_runs_discovered_tests_and_propagates_failure(self) -> None:
        tests_dir = self.root / "tests"
        tests_dir.mkdir()
        smoke = tests_dir / "test_speedrun_smoke.py"
        smoke.write_text(
            "import unittest\n"
            "class Smoke(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        proc = self.run_dev("check")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Ran 1 test", proc.stdout + proc.stderr)
        self.assertIn("tests: PASS", proc.stdout)
        self.assertIn("check: PASS", proc.stdout)

        smoke.write_text(
            "import unittest\n"
            "class Smoke(unittest.TestCase):\n"
            "    def test_fail(self):\n"
            "        self.fail('synthetic failure')\n",
            encoding="utf-8",
        )
        proc = self.run_dev("check")
        self.assertNotEqual(proc.returncode, 0)
        combined = proc.stdout + proc.stderr
        self.assertIn("synthetic failure", combined)
        self.assertIn("tests: FAIL", proc.stdout)
        self.assertIn("check: FAIL", proc.stdout)

    def test_check_fails_on_validator_error(self) -> None:
        manifest = self.read_manifest()
        manifest["rules"]["qualification"] = "A run qualifies whenever it is gifted."
        self.manifest_path.write_text(
            json.dumps(manifest, indent=4) + "\n", encoding="utf-8"
        )
        proc = self.run_dev("check", "--no-tests")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("validate_board: FAIL", proc.stdout)
        self.assertIn("check: FAIL", proc.stdout)

    def test_check_detects_orphan_run(self) -> None:
        source = self.data / "run-swe2-groknight.json"
        orphan = self.data / "run-orphan-demo.json"
        orphan_data = json.loads(source.read_text(encoding="utf-8"))
        orphan_data["id"] = "orphan-demo"
        orphan.write_text(json.dumps(orphan_data, indent=2) + "\n", encoding="utf-8")

        proc = self.run_dev("check", "--no-tests")
        self.assertNotEqual(proc.returncode, 0)
        combined = proc.stdout + proc.stderr
        self.assertIn("orphan run scan: FAIL", combined)
        self.assertIn("run-orphan-demo.json", combined)
        self.assertIn("check: FAIL", proc.stdout)

    def test_check_fails_without_tests_directory(self) -> None:
        proc = self.run_dev("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("tests: FAIL", proc.stderr)
        self.assertIn("check: FAIL", proc.stdout)


class NewRunCommandTests(SpeedrunDevTestCase):
    def test_new_run_creates_null_skeleton_and_appends_manifest(self) -> None:
        manifest_before = self.read_manifest()
        proc = self.run_dev(
            "new-run",
            "--id",
            "demo-run",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
            "--title",
            "Demo Run",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        run_path = self.data / "run-demo-run.json"
        self.assertTrue(run_path.is_file())
        self.assertIn(str(run_path.resolve()), proc.stdout)

        manifest_after = self.read_manifest()
        self.assertEqual(
            manifest_after["runs"],
            manifest_before["runs"] + ["data/run-demo-run.json"],
        )

        skeleton = json.loads(run_path.read_text(encoding="utf-8"))
        self.assertEqual(skeleton["id"], "demo-run")
        self.assertEqual(skeleton["title"], "Demo Run")
        self.assertEqual(skeleton["provider"], "*")
        self.assertEqual(skeleton["category"], "seed")
        self.assertEqual(skeleton["category_variant"], "subscription-burn")
        self.assertIsNone(skeleton["budget_usd"])
        self.assertIsNone(skeleton["status"])
        metrics = skeleton["standard_metrics"]
        self.assertEqual(list(metrics.keys()), STANDARD_METRIC_FIELDS)
        self.assertTrue(all(value is None for value in metrics.values()))

        # The skeleton is intentionally incomplete: validator must reject it.
        validation = self.run_validator()
        self.assertNotEqual(validation.returncode, 0)
        self.assertIn("demo-run", validation.stdout + validation.stderr)

    def test_new_run_custom_file_path(self) -> None:
        proc = self.run_dev(
            "new-run",
            "--id",
            "custom-run",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
            "--file",
            "data/run-custom-file.json",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((self.data / "run-custom-file.json").is_file())
        self.assertIn("data/run-custom-file.json", self.read_manifest()["runs"])

        proc = self.run_dev(
            "new-run",
            "--id",
            "bare-run",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
            "--file",
            "run-bare.json",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((self.data / "run-bare.json").is_file())
        self.assertIn("data/run-bare.json", self.read_manifest()["runs"])

    def test_new_run_rejects_duplicates_and_invalid_inputs_without_mutation(self) -> None:
        manifest_bytes = self.manifest_path.read_bytes()
        existing_bytes = (self.data / "run-swe2-groknight.json").read_bytes()

        # Duplicate existing run id (different default filename).
        proc = self.run_dev(
            "new-run",
            "--id",
            "veigapunk-swe2-groknight",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("duplicate run id", proc.stderr)

        # Duplicate path already listed in manifest and on disk.
        proc = self.run_dev(
            "new-run",
            "--id",
            "brand-new-run",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
            "--file",
            "data/run-swe2-groknight.json",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("already listed", proc.stderr)

        # Unknown category / variant / unsafe id.
        proc = self.run_dev(
            "new-run",
            "--id",
            "another-run",
            "--category",
            "nope",
            "--variant",
            "subscription-burn",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unknown category", proc.stderr)
        proc = self.run_dev(
            "new-run",
            "--id",
            "another-run",
            "--category",
            "seed",
            "--variant",
            "nope",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unknown category_variant", proc.stderr)
        proc = self.run_dev(
            "new-run",
            "--id",
            "../escape",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("invalid run id", proc.stderr)
        proc = self.run_dev(
            "new-run",
            "--id",
            "demo\n",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("invalid run id", proc.stderr)
        proc = self.run_dev(
            "new-run",
            "--id",
            "escape-file-run",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
            "--file",
            "../outside.json",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--file must resolve inside", proc.stderr)

        self.assertEqual(self.manifest_path.read_bytes(), manifest_bytes)
        self.assertEqual(
            (self.data / "run-swe2-groknight.json").read_bytes(), existing_bytes
        )
        self.assertEqual(
            sorted(path.name for path in self.data.glob("run-*.json")),
            sorted(
                path.name
                for path in (SPEEDRUN / "data").glob("run-*.json")
            ),
        )

    def test_new_run_rejects_duplicate_pending_manifest_path_spelling(self) -> None:
        manifest = self.read_manifest()
        manifest["runs"].append("./data/run-pending.json")
        self.manifest_path.write_text(
            json.dumps(manifest, indent=4) + "\n", encoding="utf-8"
        )
        manifest_bytes = self.manifest_path.read_bytes()
        proc = self.run_dev(
            "new-run",
            "--id",
            "pending",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
            "--file",
            "data/run-pending.json",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("already listed", proc.stderr)
        self.assertEqual(self.manifest_path.read_bytes(), manifest_bytes)
        self.assertFalse((self.data / "run-pending.json").exists())

    def test_new_run_rejects_overwrite_of_existing_unlisted_file(self) -> None:
        target = self.data / "run-manual.json"
        target.write_text('{"id": "manual"}\n', encoding="utf-8")
        before = target.read_bytes()
        manifest_before = self.manifest_path.read_bytes()
        proc = self.run_dev(
            "new-run",
            "--id",
            "manual",
            "--category",
            "seed",
            "--variant",
            "subscription-burn",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(self.manifest_path.read_bytes(), manifest_before)


class TaxonomyCommandsTests(SpeedrunDevTestCase):
    def test_new_category_proposed_default_and_valid(self) -> None:
        before = self.read_taxonomy()
        max_order = max(
            meta["order"]
            for meta in before["categories"].values()
            if isinstance(meta.get("order"), int)
        )
        proc = self.run_dev(
            "new-category",
            "--slug",
            "demo-category",
            "--label",
            "Demo category",
            "--description",
            "Proposed category created by the test suite.",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        after = self.read_taxonomy()
        entry = after["categories"]["demo-category"]
        self.assertEqual(entry["label"], "Demo category")
        self.assertEqual(
            entry["description"], "Proposed category created by the test suite."
        )
        self.assertEqual(entry["order"], max_order + 10)
        self.assertEqual(entry["status"], "proposed")
        self.assertEqual(entry["aliases"], [])
        self.assertEqual(entry["variants"], {})
        self.assertEqual(
            {key: value for key, value in after.items() if key != "categories"},
            {key: value for key, value in before.items() if key != "categories"},
        )
        self.assertEqual(self.run_validator().returncode, 0)

    def test_new_category_rejects_invalid_and_duplicate_without_mutation(self) -> None:
        original = self.taxonomy_path.read_bytes()
        cases = [
            (
                [
                    "new-category",
                    "--slug",
                    "seed",
                    "--label",
                    "Dup",
                    "--description",
                    "Duplicate slug.",
                ],
                "duplicate slug",
            ),
            (
                [
                    "new-category",
                    "--slug",
                    "Bad Slug",
                    "--label",
                    "Bad",
                    "--description",
                    "Invalid slug.",
                ],
                "slug",
            ),
            (
                [
                    "new-category",
                    "--slug",
                    "empty-label",
                    "--label",
                    "",
                    "--description",
                    "Missing label.",
                ],
                "missing label",
            ),
            (
                [
                    "new-category",
                    "--slug",
                    "deprecated-no-meta",
                    "--label",
                    "Deprecated",
                    "--description",
                    "Deprecated without metadata.",
                    "--status",
                    "deprecated",
                ],
                "deprecated",
            ),
            (
                [
                    "new-category",
                    "--slug",
                    "active-no-variant",
                    "--label",
                    "Active",
                    "--description",
                    "Active without an active variant.",
                    "--status",
                    "active",
                ],
                "active category",
            ),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                proc = self.run_dev(*args)
                self.assertNotEqual(proc.returncode, 0)
                combined = proc.stdout + proc.stderr
                self.assertIn(expected, combined)
                self.assertEqual(self.taxonomy_path.read_bytes(), original)

    def test_new_variant_proposed_default_and_valid(self) -> None:
        before = self.read_taxonomy()
        seed_variants = before["categories"]["seed"]["variants"]
        max_order = max(
            meta["order"]
            for meta in seed_variants.values()
            if isinstance(meta.get("order"), int)
        )
        proc = self.run_dev(
            "new-variant",
            "--category",
            "seed",
            "--slug",
            "demo-variant",
            "--label",
            "Demo variant",
            "--description",
            "Proposed variant created by the test suite.",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        after = self.read_taxonomy()
        entry = after["categories"]["seed"]["variants"]["demo-variant"]
        self.assertEqual(entry["label"], "Demo variant")
        self.assertEqual(
            entry["description"], "Proposed variant created by the test suite."
        )
        self.assertEqual(entry["order"], max_order + 10)
        self.assertEqual(entry["status"], "proposed")
        self.assertEqual(entry["aliases"], [])
        self.assertEqual(self.run_validator().returncode, 0)

    def test_new_variant_rejects_invalid_and_duplicate_without_mutation(self) -> None:
        original = self.taxonomy_path.read_bytes()
        cases = [
            (
                [
                    "new-variant",
                    "--category",
                    "seed",
                    "--slug",
                    "quota-fleet",
                    "--label",
                    "Dup",
                    "--description",
                    "Duplicate slug across categories.",
                ],
                "duplicate slug",
            ),
            (
                [
                    "new-variant",
                    "--category",
                    "seed",
                    "--slug",
                    "subscription-burn",
                    "--label",
                    "Dup",
                    "--description",
                    "Duplicate slug in same category.",
                ],
                "duplicate slug",
            ),
            (
                [
                    "new-variant",
                    "--category",
                    "missing-cat",
                    "--slug",
                    "new-var",
                    "--label",
                    "New",
                    "--description",
                    "Unknown category.",
                ],
                "unknown category",
            ),
            (
                [
                    "new-variant",
                    "--category",
                    "seed",
                    "--slug",
                    "Invalid_Slug",
                    "--label",
                    "Bad",
                    "--description",
                    "Invalid slug.",
                ],
                "slug",
            ),
            (
                [
                    "new-variant",
                    "--category",
                    "seed",
                    "--slug",
                    "active-without-run",
                    "--label",
                    "Active",
                    "--description",
                    "Active variant with no run.",
                    "--status",
                    "active",
                ],
                "active variant",
            ),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                proc = self.run_dev(*args)
                self.assertNotEqual(proc.returncode, 0)
                combined = proc.stdout + proc.stderr
                self.assertIn(expected, combined)
                self.assertEqual(self.taxonomy_path.read_bytes(), original)


class PreviewCommandTests(SpeedrunDevTestCase):
    def _start_preview(self, *args: str) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, str(self.script), "preview", *args],
            cwd=str(self.elsewhere),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def _discard_preview(self, proc: subprocess.Popen) -> None:
        try:
            if proc.poll() is None:
                try:
                    proc.send_signal(signal.SIGINT)
                except ProcessLookupError:
                    pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        finally:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

    def _stop_preview(self, proc: subprocess.Popen) -> None:
        try:
            if proc.poll() is None:
                try:
                    proc.send_signal(signal.SIGINT)
                except ProcessLookupError:
                    pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                self.fail("preview did not stop after SIGINT")
            stderr = proc.stderr.read() if proc.stderr else ""
            self.assertEqual(proc.returncode, 0, stderr)
        finally:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

    def _read_preview_url(self, proc: subprocess.Popen, timeout: float = 5) -> str:
        ready, _, _ = select.select([proc.stdout], [], [], timeout)
        if not ready:
            self.fail("preview did not print its URL in time")
        line = proc.stdout.readline().strip()
        if not line:
            stderr = proc.stderr.read() if proc.stderr else ""
            self.fail(f"preview exited before printing URL: {stderr}")
        return line

    def test_preview_explicit_port_serves_speedrun_root(self) -> None:
        proc = None
        line = ""
        port = 0
        for _ in range(3):
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            proc = self._start_preview("--port", str(port))
            ready, _, _ = select.select([proc.stdout], [], [], 5)
            if ready:
                line = proc.stdout.readline().strip()
            if line:
                break
            self._discard_preview(proc)
            proc = None
        self.assertIsNotNone(proc)
        assert proc is not None
        self.assertEqual(line, f"http://127.0.0.1:{port}/index.html")
        try:
            with urllib.request.urlopen(line, timeout=5) as response:
                self.assertEqual(response.status, 200)
                html = response.read().decode("utf-8")
            self.assertIn("<html", html.lower())
            manifest_url = f"http://127.0.0.1:{port}/data/manifest.json"
            with urllib.request.urlopen(manifest_url, timeout=5) as response:
                self.assertEqual(response.status, 200)
                manifest = json.loads(response.read().decode("utf-8"))
            self.assertEqual(manifest["board_name"], "Token Speedrun")
        finally:
            self._stop_preview(proc)

    def test_preview_port_zero_uses_ephemeral_port(self) -> None:
        proc = self._start_preview("--port", "0")
        try:
            line = self._read_preview_url(proc)
            match = re.fullmatch(r"http://127\.0\.0\.1:(\d+)/index\.html", line)
            self.assertIsNotNone(match, line)
            assert match is not None
            self.assertGreater(int(match.group(1)), 0)
            with urllib.request.urlopen(line, timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertIn("Token Speedrun", response.read().decode("utf-8"))
        finally:
            self._stop_preview(proc)


if __name__ == "__main__":
    unittest.main()
