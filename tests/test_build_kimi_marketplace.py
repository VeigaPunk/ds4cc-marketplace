import hashlib
import importlib.util
import json
import stat
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-kimi-marketplace.py"
SPEC = importlib.util.spec_from_file_location("build_kimi_marketplace", SCRIPT)
BUILDER = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(BUILDER)


class KimiMarketplaceTests(unittest.TestCase):
    def build(self, output: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["python3", str(SCRIPT), "--root", str(ROOT), "--output", str(output)],
            text=True,
            capture_output=True,
            check=True,
        )

    def test_builds_20_exact_deterministic_archives_and_catalog(self):
        with tempfile.TemporaryDirectory() as first_tmp, tempfile.TemporaryDirectory() as second_tmp:
            first = Path(first_tmp)
            second = Path(second_tmp)
            self.build(first)
            self.build(second)
            catalog = json.loads((first / "marketplace.json").read_text())
            self.assertEqual(catalog["version"], "1")
            self.assertEqual(len(catalog["plugins"]), 20)
            self.assertEqual(
                [entry["id"] for entry in catalog["plugins"]],
                sorted(entry["id"] for entry in catalog["plugins"]),
            )
            artifacts = sorted((first / "artifacts").glob("*.zip"))
            self.assertEqual(len(artifacts), 20)

            for entry in catalog["plugins"]:
                artifact = first / entry["source"][2:]
                twin = second / entry["source"][2:]
                self.assertTrue(artifact.is_file())
                self.assertEqual(artifact.read_bytes(), twin.read_bytes())
                self.assertEqual(
                    hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    hashlib.sha256(twin.read_bytes()).hexdigest(),
                )
                manifest_path = ROOT / "marketplace" / "plugins" / entry["id"] / "kimi.plugin.json"
                manifest, expected_files = BUILDER.load_plugin(manifest_path)
                self.assertEqual(entry["version"], manifest["version"])
                self.assertEqual(entry["description"], manifest["description"])
                with zipfile.ZipFile(artifact) as archive:
                    self.assertEqual(archive.namelist(), sorted(expected_files))
                    self.assertIn("kimi.plugin.json", archive.namelist())
                    for info in archive.infolist():
                        self.assertEqual(info.date_time, BUILDER.FIXED_TIME)
                        self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED)
                        self.assertEqual(info.create_system, 3)
                        self.assertEqual((info.external_attr >> 16) & 0o177777, stat.S_IFREG | 0o644)
                    archived_manifest = json.loads(archive.read("kimi.plugin.json"))
                    self.assertEqual(archived_manifest["name"], entry["id"])
                    self.assertEqual(archived_manifest["version"], entry["version"])

    def test_root_manifest_supports_direct_repository_install(self):
        manifest, files = BUILDER.load_plugin(ROOT / "kimi.plugin.json")
        self.assertEqual(manifest["name"], "ds4cc-marketplace")
        self.assertEqual(
            manifest["skills"], "./marketplace/plugins/ds4cc/skills/"
        )
        self.assertIn(
            "marketplace/plugins/ds4cc/skills/ds4cc-docs/SKILL.md", files
        )

    def fixture(self, manifest_updates=None):
        temporary = tempfile.TemporaryDirectory()
        plugin = Path(temporary.name) / "safe-plugin"
        skill = plugin / "skills" / "safe-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: safe-skill\ndescription: Safe test skill.\n---\n"
        )
        manifest = {
            "name": "safe-plugin",
            "version": "1.2.3",
            "description": "Safe plugin",
            "skills": "./skills/",
        }
        if manifest_updates:
            manifest.update(manifest_updates)
        path = plugin / "kimi.plugin.json"
        path.write_text(json.dumps(manifest))
        return temporary, plugin, path

    def assert_rejected(self, updates, message):
        temporary, _, path = self.fixture(updates)
        with temporary:
            with self.assertRaisesRegex(BUILDER.ValidationError, message):
                BUILDER.load_plugin(path)

    def test_rejects_traversal(self):
        self.assert_rejected({"skills": "./../skills"}, "traversal")

    def test_rejects_unsupported_agents(self):
        self.assert_rejected({"agents": "./agents/"}, "agents are unsupported")

    def test_rejects_symlink(self):
        temporary, plugin, path = self.fixture()
        with temporary:
            (plugin / "skills" / "linked").symlink_to(plugin / "skills" / "safe-skill", target_is_directory=True)
            with self.assertRaisesRegex(BUILDER.ValidationError, "symlink"):
                BUILDER.load_plugin(path)

    def test_rejects_bad_name_version_mismatch_and_frontmatter(self):
        self.assert_rejected({"name": "Bad_Name"}, "invalid plugin name")
        self.assert_rejected({"version": "1.2"}, "semantic version")
        self.assert_rejected({"version": "1.2.3-01"}, "semantic version")
        self.assert_rejected({"name": "other-plugin"}, "does not match directory")
        temporary, plugin, path = self.fixture()
        with temporary:
            (plugin / "skills" / "safe-skill" / "SKILL.md").write_text(
                "---\nname: safe-skill\ndescription:\n---\n"
            )
            with self.assertRaisesRegex(BUILDER.ValidationError, "description is empty"):
                BUILDER.load_plugin(path)

    def check(self, output: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["python3", str(SCRIPT), "--root", str(ROOT), "--output", str(output), "--check"],
            text=True,
            capture_output=True,
        )

    def snapshot(self, output: Path) -> dict:
        return {
            path.relative_to(output): (path.stat().st_ino, path.stat().st_mtime_ns)
            for path in output.rglob("*")
            if path.is_file()
        }

    def built_output(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        output = Path(temporary.name)
        self.build(output)
        return output

    def test_checked_in_catalog_and_artifacts_are_current(self):
        result = self.check(ROOT / ".kimi-plugin")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("validated 20", result.stdout)

    def test_check_and_rebuild_leave_current_output_untouched(self):
        output = self.built_output()
        before = self.snapshot(output)
        self.assertEqual(self.check(output).returncode, 0)
        self.build(output)
        self.assertEqual(self.snapshot(output), before)

    def test_check_rejects_drift_and_build_repairs_it(self):
        output = self.built_output()
        artifacts = output / "artifacts"
        victim = next(artifacts.glob("the-netsshark-*.zip"))
        other = next(artifacts.glob("ds4cc-*.zip"))
        catalog = output / "marketplace.json"
        original = {path: path.read_bytes() for path in (victim, catalog)}
        orphan = artifacts / "the-netsshark-0.0.1.zip"
        cases = {
            "missing artifact": lambda: victim.unlink(),
            "stale artifact": lambda: victim.write_bytes(other.read_bytes()),
            "unreadable artifact": lambda: victim.write_bytes(original[victim][:200]),
            "not in the catalog": lambda: orphan.write_bytes(original[victim]),
            "catalog is stale": lambda: catalog.write_bytes(original[catalog] + b"\n"),
        }
        for message, damage in cases.items():
            with self.subTest(message):
                damage()
                damaged = self.snapshot(output)
                result = self.check(output)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.snapshot(output), damaged)
                self.build(output)
                self.assertEqual(self.check(output).returncode, 0)
                self.assertFalse(orphan.exists())
                for path, data in original.items():
                    self.assertEqual(path.read_bytes(), data)

    def test_archive_from_another_deflate_build_is_current(self):
        output = self.built_output()
        artifact = next((output / "artifacts").glob("ds4cc-*.zip"))
        with zipfile.ZipFile(artifact) as archive:
            members = [(info, archive.read(info)) for info in archive.infolist()]
        size = artifact.stat().st_size
        with zipfile.ZipFile(artifact, "w") as archive:
            for info, data in members:
                archive.writestr(info, data, compresslevel=1)
        self.assertNotEqual(artifact.stat().st_size, size)
        before = self.snapshot(output)
        self.assertEqual(self.check(output).returncode, 0)
        self.build(output)
        self.assertEqual(self.snapshot(output), before)

    def test_interrupted_write_keeps_the_previous_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "plugin.zip"
            target.write_bytes(b"previous")
            with mock.patch.object(BUILDER.os, "replace", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    BUILDER.write_atomic(target, b"next")
            self.assertEqual(target.read_bytes(), b"previous")
            self.assertEqual(list(Path(temporary).iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
