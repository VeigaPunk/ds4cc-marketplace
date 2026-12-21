from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
NODE = shutil.which("node") or "node"
MANAGED_NOTE = "# Enable OpenCode Exa-backed websearch (managed by install-opencode-agents.mjs)"
EXA_EXPORT = "export OPENCODE_ENABLE_EXA=1"


class OpenCodeScriptsCliTests(unittest.TestCase):
    def make_temp_dir(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def make_env(self, home: Path) -> dict[str, str]:
        env = os.environ.copy()
        env.pop("XDG_CONFIG_HOME", None)
        env["HOME"] = str(home)
        return env

    def run_script(self, script: str, args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [NODE, str(SCRIPTS / script), *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_unknown_argument_exits_2_for_all_scripts(self) -> None:
        for script in (
            "validate-agent-payloads.mjs",
            "check-opencode-install.mjs",
            "install-opencode-agents.mjs",
        ):
            with self.subTest(script=script):
                base = self.make_temp_dir()
                home = base / "home"
                home.mkdir()
                tmpdir = base / "tmp"
                tmpdir.mkdir()
                env = self.make_env(home)
                env["TMPDIR"] = str(tmpdir)

                proc = self.run_script(script, ["--definitely-unknown"], env)

                self.assertEqual(proc.returncode, 2)
                self.assertIn("Error: unknown argument: --definitely-unknown", proc.stderr)
                self.assertEqual(list(tmpdir.iterdir()), [])
                self.assertEqual(list(home.iterdir()), [])

    def test_dry_run_writes_nothing(self) -> None:
        base = self.make_temp_dir()
        home = base / "home"
        home.mkdir()
        env = self.make_env(home)
        bashrc = home / ".bashrc"
        bashrc.write_text("user rc line\n", encoding="utf-8")

        global_run = self.run_script("install-opencode-agents.mjs", ["--global", "--dry-run"], env)
        self.assertEqual(global_run.returncode, 0, global_run.stderr)
        self.assertIn("the-architect.md", global_run.stdout)
        self.assertIn(str(bashrc), global_run.stdout)
        self.assertFalse((home / ".config").exists())
        self.assertEqual(bashrc.read_text(encoding="utf-8"), "user rc line\n")

        project = base / "project"
        project.mkdir()
        project_run = self.run_script(
            "install-opencode-agents.mjs",
            ["--project", str(project), "--dry-run"],
            env,
        )
        self.assertEqual(project_run.returncode, 0, project_run.stderr)
        self.assertIn("the-architect.md", project_run.stdout)
        self.assertIn(str(project / ".opencode" / "agents" / "orch.md"), project_run.stdout)
        self.assertFalse((project / ".opencode").exists())

    def test_check_fails_before_install_and_passes_after(self) -> None:
        base = self.make_temp_dir()
        home = base / "home"
        home.mkdir()
        env = self.make_env(home)
        bashrc = home / ".bashrc"
        bashrc.write_text("user rc line\n", encoding="utf-8")

        before = self.run_script("install-opencode-agents.mjs", ["--global", "--check"], env)
        self.assertEqual(before.returncode, 1)
        self.assertIn("missing", before.stdout)
        self.assertIn("the-architect.md", before.stdout)
        self.assertIn(str(bashrc), before.stdout)
        self.assertFalse((home / ".config").exists())
        self.assertEqual(bashrc.read_text(encoding="utf-8"), "user rc line\n")

        install = self.run_script("install-opencode-agents.mjs", ["--global"], env)
        self.assertEqual(install.returncode, 0, install.stderr)

        after = self.run_script("install-opencode-agents.mjs", ["--global", "--check"], env)
        self.assertEqual(after.returncode, 0, after.stdout + after.stderr)

    def test_uninstall_round_trip_restores_shell_files_and_removes_18_agents(self) -> None:
        base = self.make_temp_dir()
        home = base / "home"
        home.mkdir()
        env = self.make_env(home)
        bashrc = home / ".bashrc"
        zshenv = home / ".zshenv"
        bashrc_bytes = b"user rc line\n"
        zshenv_bytes = b'export ZDOTDIR="$HOME"\n'
        bashrc.write_bytes(bashrc_bytes)
        zshenv.write_bytes(zshenv_bytes)
        os.chmod(bashrc, 0o640)
        os.chmod(zshenv, 0o600)
        bashrc_mode = stat.S_IMODE(os.stat(bashrc).st_mode)
        zshenv_mode = stat.S_IMODE(os.stat(zshenv).st_mode)

        install = self.run_script("install-opencode-agents.mjs", ["--global"], env)
        self.assertEqual(install.returncode, 0, install.stderr)
        destination = home / ".config" / "opencode" / "agents"
        self.assertTrue(destination.is_dir())
        self.assertEqual(len(list(destination.glob("*.md"))), 18)
        self.assertEqual(stat.S_IMODE(os.stat(bashrc).st_mode), bashrc_mode)
        self.assertEqual(stat.S_IMODE(os.stat(zshenv).st_mode), zshenv_mode)
        self.assertIn(MANAGED_NOTE, bashrc.read_text(encoding="utf-8"))
        self.assertIn(MANAGED_NOTE, zshenv.read_text(encoding="utf-8"))

        uninstall = self.run_script("install-opencode-agents.mjs", ["--global", "--uninstall"], env)
        self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
        self.assertEqual(bashrc.read_bytes(), bashrc_bytes)
        self.assertEqual(zshenv.read_bytes(), zshenv_bytes)
        self.assertEqual(stat.S_IMODE(os.stat(bashrc).st_mode), bashrc_mode)
        self.assertEqual(stat.S_IMODE(os.stat(zshenv).st_mode), zshenv_mode)
        self.assertTrue(destination.is_dir())
        self.assertEqual(list(destination.iterdir()), [])
        self.assertIn("Removed 18;", uninstall.stdout)

        second = self.run_script("install-opencode-agents.mjs", ["--global", "--uninstall"], env)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("Removed 0;", second.stdout)
        self.assertTrue(destination.is_dir())
        self.assertEqual(bashrc.read_bytes(), bashrc_bytes)
        self.assertEqual(zshenv.read_bytes(), zshenv_bytes)

    def test_uninstall_refuses_modified_agent_and_removes_nothing(self) -> None:
        base = self.make_temp_dir()
        home = base / "home"
        home.mkdir()
        env = self.make_env(home)
        project = base / "project"
        project.mkdir()

        install = self.run_script("install-opencode-agents.mjs", ["--project", str(project)], env)
        self.assertEqual(install.returncode, 0, install.stderr)
        destination = project / ".opencode" / "agents"
        before = sorted(path.name for path in destination.iterdir())
        self.assertEqual(len(before), 18)

        modified = destination / "the-architect.md"
        original = modified.read_text(encoding="utf-8")
        modified.write_text(original + "\nuser edit\n", encoding="utf-8")

        uninstall = self.run_script(
            "install-opencode-agents.mjs",
            ["--project", str(project), "--uninstall"],
            env,
        )
        self.assertEqual(uninstall.returncode, 1)
        self.assertIn("different content", uninstall.stderr)
        self.assertIn(str(modified), uninstall.stderr)
        self.assertEqual(sorted(path.name for path in destination.iterdir()), before)
        self.assertEqual(modified.read_text(encoding="utf-8"), original + "\nuser edit\n")

    def test_user_owned_export_without_note_survives(self) -> None:
        base = self.make_temp_dir()
        home = base / "home"
        home.mkdir()
        env = self.make_env(home)
        bashrc = home / ".bashrc"
        bashrc.write_text("user rc line\n", encoding="utf-8")

        install = self.run_script("install-opencode-agents.mjs", ["--global"], env)
        self.assertEqual(install.returncode, 0, install.stderr)
        installed = bashrc.read_text(encoding="utf-8")
        self.assertIn(MANAGED_NOTE, installed)
        self.assertIn(EXA_EXPORT, installed)

        with bashrc.open("a", encoding="utf-8") as handle:
            handle.write(f"user owned\n{EXA_EXPORT}\n")

        uninstall = self.run_script("install-opencode-agents.mjs", ["--global", "--uninstall"], env)
        self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
        final = bashrc.read_text(encoding="utf-8")
        self.assertEqual(final, f"user rc line\nuser owned\n{EXA_EXPORT}\n")
        self.assertEqual(final.count(EXA_EXPORT), 1)
        self.assertNotIn(MANAGED_NOTE, final)

    def test_symlinked_bashrc_is_refused_before_agent_writes(self) -> None:
        base = self.make_temp_dir()
        home = base / "home"
        home.mkdir()
        env = self.make_env(home)
        real_bashrc = home / "real-bashrc"
        real_bashrc.write_text("user rc line\n", encoding="utf-8")
        bashrc = home / ".bashrc"
        bashrc.symlink_to(real_bashrc)

        proc = self.run_script("install-opencode-agents.mjs", ["--global"], env)

        self.assertEqual(proc.returncode, 1)
        self.assertIn("refusing symlink shell config", proc.stderr)
        self.assertTrue(bashrc.is_symlink())
        self.assertFalse((home / ".config").exists())
        self.assertEqual(real_bashrc.read_text(encoding="utf-8"), "user rc line\n")


if __name__ == "__main__":
    unittest.main()
