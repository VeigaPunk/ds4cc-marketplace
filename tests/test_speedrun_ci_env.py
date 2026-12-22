"""CI environment and workflow invariants for the Token Speedrun contract suite.

The Chromium DOM smoke tests skip when no browser binary is available so local
contributors without a browser can still run the pure Python tests. CI must not
silently take that path: these tests fail when CI lacks Node or a headless
browser, and assert that the validate workflow carries a browser availability
guard plus the speedrun test-discovery command, and that the Pages workflow
deploys only after that same workflow has passed.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"
VALIDATE_WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"
PAGES_WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"

TEST_COMMAND = (
    "python3 -m unittest discover -s tests -p 'test_speedrun*.py' -v"
)
VALIDATE_BOARD_COMMAND = (
    "python3 speedrun/scripts/validate_board.py "
    "--base speedrun/data --taxonomy speedrun/data/categories.json"
)
OLD_TEST_COMMAND = "python3 -m unittest -v tests.test_speedrun_board"
GUARD_STEP_NAME = "Verify Node and headless browser availability"
BROWSER_NAMES = (
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
    "chrome",
)
BROWSER_PATHS = (
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
)


def find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    fnm = Path.home() / ".local" / "share" / "fnm" / "aliases" / "default" / "bin" / "node"
    if fnm.is_file():
        return str(fnm)
    return None


def find_browser() -> str | None:
    for name in BROWSER_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for path in BROWSER_PATHS:
        if Path(path).is_file():
            return path
    return None


def is_ci() -> bool:
    return os.environ.get("CI", "").strip().lower() in {"1", "true", "yes", "on"}


class CiEnvironmentTests(unittest.TestCase):
    def test_node_can_syntax_check_speedrun_modules(self):
        node = find_node()
        self.assertIsNotNone(
            node, "node executable not found; CI must provide Node 22"
        )
        modules = sorted(SPEEDRUN.glob("*.js"))
        self.assertTrue(modules, "no speedrun JS modules found")
        for path in modules:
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

    def test_browser_binary_available(self):
        browser = find_browser()
        if browser is None:
            self.assertFalse(
                is_ci(),
                "CI is set but no chromium/google-chrome binary was found; "
                "headless DOM smoke tests would silently skip",
            )
            self.skipTest(
                "headless chromium/chrome binary not found (non-CI environment)"
            )
        browser_path = Path(browser)
        self.assertTrue(browser_path.is_file(), browser)
        self.assertTrue(os.access(browser, os.X_OK), browser)
        proc = subprocess.run(
            [browser, "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"{browser} --version failed:\n{proc.stdout}\n{proc.stderr}",
        )


class WorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflows = {"validate.yml": VALIDATE_WORKFLOW.read_text(encoding="utf-8")}
        cls.pages = PAGES_WORKFLOW.read_text(encoding="utf-8")

    def test_workflows_unify_node_22(self):
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                self.assertIn("actions/setup-node@v4", text)
                self.assertEqual(
                    len(re.findall(r"node-version:", text)), 1, name
                )
                self.assertRegex(
                    text, r"(?m)^\s*node-version:\s*['\"]?22['\"]?\s*$"
                )
                self.assertNotRegex(text, r"node-version:\s*['\"]?20['\"]?")

    def test_workflows_have_browser_availability_guard_before_tests(self):
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                self.assertIn(GUARD_STEP_NAME, text)
                self.assertIn("command -v node", text)
                self.assertIn("node --version", text)
                guard_lines = [
                    line
                    for line in text.splitlines()
                    if "command -v chromium" in line
                ]
                self.assertTrue(
                    guard_lines, f"{name}: missing browser discovery command"
                )
                guard_line = guard_lines[0]
                for browser_name in BROWSER_NAMES:
                    self.assertIn(
                        f"command -v {browser_name}",
                        guard_line,
                        f"{name}: guard must probe {browser_name}",
                    )
                self.assertRegex(guard_line, r"\|\|\s*true")
                self.assertRegex(text, r'if \[ -z "\$browser" \]')
                self.assertRegex(text, r"exit\s+1")
                guard_index = text.index(GUARD_STEP_NAME)
                test_index = text.index(TEST_COMMAND)
                self.assertLess(
                    guard_index,
                    test_index,
                    f"{name}: browser guard must precede tests",
                )

    def test_workflows_run_validate_board_and_speedrun_discovery(self):
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                self.assertIn(TEST_COMMAND, text)
                self.assertNotIn(OLD_TEST_COMMAND, text)
                self.assertIn(VALIDATE_BOARD_COMMAND, text)
                self.assertLess(
                    text.index(GUARD_STEP_NAME),
                    text.index(TEST_COMMAND),
                    f"{name}: browser guard must precede tests",
                )

    def test_pages_deploys_only_after_the_validate_workflow(self):
        self.assertRegex(self.workflows["validate.yml"], r"(?m)^  workflow_call:$")
        jobs = dict(re.findall(r"(?ms)^  (\w+):\n(.*?)(?=^  \w|\Z)", self.pages.split("\njobs:\n", 1)[1]))
        self.assertEqual(set(jobs), {"validate", "deploy"})
        self.assertRegex(jobs["validate"], r"(?m)^    uses: \./\.github/workflows/validate\.yml$")
        self.assertRegex(jobs["deploy"], r"(?m)^    needs: validate$")
        # A condition or a tolerated failure would let an unchecked tree through.
        self.assertNotRegex(self.pages, r"(?m)^\s*(?:- )?(?:if|continue-on-error):")
        self.assertNotRegex(self.workflows["validate.yml"], r"(?m)^\s*(?:- )?(?:if|continue-on-error):")

    def test_pages_workflow_keeps_upload_order(self):
        deploy = self.pages[self.pages.index("needs: validate"):]
        self.assertLess(
            deploy.index("configure-pages@v5"),
            deploy.index("upload-pages-artifact@v3"),
        )
        self.assertLess(
            deploy.index("upload-pages-artifact@v3"),
            deploy.index("deploy-pages@v4"),
        )


if __name__ == "__main__":
    unittest.main()
