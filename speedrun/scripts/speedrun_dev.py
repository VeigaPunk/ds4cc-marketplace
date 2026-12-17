#!/usr/bin/env python3
"""Authoring, validation and preview helper for the Token Speedrun board.

Stdlib-only. All paths resolve from this file's repository root (or ``--root``),
so every command works from any current working directory:

    python3 speedrun/scripts/speedrun_dev.py check [--no-tests]
    python3 speedrun/scripts/speedrun_dev.py preview [--port 0|N]
    python3 speedrun/scripts/speedrun_dev.py new-run --id <id> --category <cat> --variant <var> [--file <path>] [--title <t>]
    python3 speedrun/scripts/speedrun_dev.py new-category --slug <slug> --label <label> --description <text> [--status proposed]
    python3 speedrun/scripts/speedrun_dev.py new-variant --category <cat> --slug <slug> --label <label> --description <text> [--status proposed]
"""

from __future__ import annotations

import argparse
import copy
import functools
import http.server
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

STANDARD_METRIC_FIELDS = (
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
)

AXIS_ORDER = (
    "honesty",
    "completeness",
    "consistency",
    "compatibility",
    "ux",
    "tests",
    "docs",
)

RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]

REPORT_SUMMARY_JS = r"""
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const root = process.env.SPEEDRUN_ROOT;
if (!root) throw new Error("SPEEDRUN_ROOT is required");
const speedrunDir = path.join(root, "speedrun");
const dataDir = path.join(speedrunDir, "data");
const reportModule = await import(
  pathToFileURL(path.join(speedrunDir, "report.js")).href
);
const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const resolveDatasetPath = (rel) => {
  for (const candidate of [path.join(dataDir, rel), path.join(speedrunDir, rel)]) {
    if (fs.existsSync(candidate)) return candidate;
  }
  throw new Error(`path does not resolve: ${rel}`);
};
const manifest = readJson(path.join(dataDir, "manifest.json"));
const taxonomyRel = manifest.taxonomy || "data/categories.json";
const taxonomy = readJson(resolveDatasetPath(taxonomyRel));
const runEntries = Array.isArray(manifest.runs) ? manifest.runs : [];
const runs = runEntries.map((rel) => readJson(resolveDatasetPath(rel)));
const report = reportModule.buildReport(runs, taxonomy, manifest);
const score = reportModule.scoreDataset(runs, taxonomy, manifest);
console.log(
  JSON.stringify({
    report: {
      dataset: report.dataset,
      status_counts: report.status_counts,
      qualification: report.qualification,
      api_ceiling: report.api_ceiling,
      comparability: {
        flat_cross_category_ranking:
          report.comparability && report.comparability.flat_cross_category_ranking,
      },
    },
    score,
  })
);
"""


class CliError(Exception):
    """User-facing error that exits nonzero without a traceback."""


def _paths(root: Path) -> dict[str, Path]:
    speedrun = root / "speedrun"
    data = speedrun / "data"
    return {
        "root": root,
        "speedrun": speedrun,
        "data": data,
        "manifest": data / "manifest.json",
        "taxonomy": data / "categories.json",
        "validate_board": speedrun / "scripts" / "validate_board.py",
        "report_js": speedrun / "report.js",
        "tests": root / "tests",
    }


def _load_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CliError(f"{label} not found: {path}") from None
    except OSError as exc:
        raise CliError(f"{label} cannot be read ({path}): {exc}") from None
    except json.JSONDecodeError as exc:
        raise CliError(f"{label} is not valid JSON ({path}): {exc}") from None


def _write_json_atomic(path: Path, value: Any, *, indent: int = 2) -> None:
    path = Path(path)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=indent, ensure_ascii=False)
            handle.write("\n")
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _resolve_manifest_entry(data_dir: Path, rel: str) -> Path | None:
    """Resolve a manifest path the same way validate_board.py does."""
    for candidate in (data_dir / rel, data_dir.parent / rel):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _normalized_manifest_rel(data_dir: Path, rel: str) -> str:
    """Return a manifest entry normalized relative to the speedrun/ root."""
    speedrun_dir = data_dir.parent.resolve()
    candidates = (data_dir / rel, data_dir.parent / rel)
    chosen = next((candidate for candidate in candidates if candidate.is_file()), None)
    if chosen is None:
        # No file yet: keep the usual spelling's target directory so a pending
        # "data/..." entry still compares equal to a new data/... output path.
        normalized_rel = rel[2:] if rel.startswith("./") else rel
        chosen = (
            data_dir.parent / normalized_rel
            if normalized_rel.startswith("data/")
            else data_dir / rel
        )
    try:
        return chosen.resolve().relative_to(speedrun_dir).as_posix()
    except ValueError:
        return rel


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    fnm = Path.home() / ".local" / "share" / "fnm" / "aliases" / "default" / "bin" / "node"
    if fnm.is_file():
        return str(fnm)
    return None


def _load_validator_module(path: Path):
    spec = importlib.util.spec_from_file_location("speedrun_validate_board", path)
    if spec is None or spec.loader is None:
        raise CliError(f"cannot load validator module: {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - surface a clean CLI error
        raise CliError(f"cannot load validator module {path}: {exc}") from None
    return module


def _manifest_runs_best_effort(paths: dict[str, Path]) -> list[dict] | None:
    try:
        manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("runs"), list):
        return None
    runs: list[dict] = []
    for rel in manifest["runs"]:
        if not isinstance(rel, str) or not rel.strip():
            continue
        resolved = _resolve_manifest_entry(paths["data"], rel)
        if resolved is None:
            continue
        try:
            run = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(run, dict):
            runs.append(run)
    return runs


def _dataset_lifecycle_errors(
    paths: dict[str, Path],
    candidate: dict,
    category: str,
    variant: str | None = None,
) -> list[str]:
    """Check the dataset coverage rules affected by a newly added entry."""
    runs = _manifest_runs_best_effort(paths)
    category_meta = candidate.get("categories", {}).get(category)
    if not isinstance(category_meta, dict):
        return []
    errors: list[str] = []
    if variant is None:
        status = category_meta.get("status")
        if status == "active":
            variants = category_meta.get("variants")
            active_variants = [
                meta
                for meta in (variants.values() if isinstance(variants, dict) else [])
                if isinstance(meta, dict) and meta.get("status") == "active"
            ]
            if not active_variants:
                errors.append(
                    f"dataset: active category {category} needs at least one active variant"
                )
        elif status in {"proposed", "deprecated"} and runs is not None:
            count = sum(
                1
                for run in runs
                if isinstance(run, dict) and run.get("category") == category
            )
            if count:
                errors.append(
                    f"dataset: {status} category {category} has {count} run(s)"
                )
        return errors

    if runs is None:
        return []
    variants = category_meta.get("variants")
    variant_meta = (
        variants.get(variant) if isinstance(variants, dict) else None
    )
    if not isinstance(variant_meta, dict):
        return []
    status = variant_meta.get("status")
    count = sum(
        1
        for run in runs
        if isinstance(run, dict)
        and run.get("category") == category
        and run.get("category_variant") == variant
    )
    if status == "active" and count < 1:
        errors.append(
            f"dataset: active variant {category}/{variant} has no run"
        )
    elif status in {"proposed", "deprecated"} and count > 0:
        errors.append(
            f"dataset: {status} variant {category}/{variant} has {count} run(s)"
        )
    return errors


def _validate_taxonomy_candidate(
    paths: dict[str, Path], candidate: dict
) -> list[str]:
    validator_path = paths["validate_board"]
    if not validator_path.is_file():
        raise CliError(f"validator not found: {validator_path}")
    module = _load_validator_module(validator_path)
    errors = list(module.validate_taxonomy(candidate))
    vocab_fn = getattr(module, "provider_vocabulary_errors", None)
    if callable(vocab_fn):
        runs = _manifest_runs_best_effort(paths)
        if runs is not None:
            try:
                errors.extend(vocab_fn(candidate, runs))
            except Exception as exc:  # noqa: BLE001 - vocabulary lint is best-effort
                errors.append(f"taxonomy: vocabulary lint failed: {exc}")
    return errors


def _all_taxonomy_names(taxonomy: Any) -> set[str]:
    names: set[str] = set()
    if not isinstance(taxonomy, dict):
        return names
    categories = taxonomy.get("categories")
    if not isinstance(categories, dict):
        return names
    for category, meta in categories.items():
        names.add(category)
        if not isinstance(meta, dict):
            continue
        aliases = meta.get("aliases")
        if isinstance(aliases, list):
            names.update(alias for alias in aliases if isinstance(alias, str))
        variants = meta.get("variants")
        if not isinstance(variants, dict):
            continue
        for variant, vmeta in variants.items():
            names.add(variant)
            if not isinstance(vmeta, dict):
                continue
            valiases = vmeta.get("aliases")
            if isinstance(valiases, list):
                names.update(alias for alias in valiases if isinstance(alias, str))
    return names


def _max_order(entries: dict) -> int:
    orders = [
        meta["order"]
        for meta in entries.values()
        if isinstance(meta, dict)
        and isinstance(meta.get("order"), int)
        and not isinstance(meta.get("order"), bool)
    ]
    return max(orders) if orders else 0


def _print_errors(errors: list[str]) -> None:
    for error in errors:
        print(f"  - {error}", file=sys.stderr)


def cmd_check(root: Path, *, no_tests: bool = False) -> int:
    paths = _paths(root)
    failures: list[str] = []

    # 1. Dataset validator.
    print("== validate_board ==")
    validator_path = paths["validate_board"]
    if not validator_path.is_file():
        print(f"validate_board: FAIL (missing {validator_path})", file=sys.stderr)
        failures.append("validate_board")
    else:
        cmd = [
            sys.executable,
            str(validator_path),
            "--base",
            "speedrun/data",
            "--taxonomy",
            "speedrun/data/categories.json",
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)
        ok = proc.returncode == 0
        if ok:
            try:
                payload = json.loads(proc.stdout)
            except json.JSONDecodeError:
                payload = None
            if not isinstance(payload, dict) or payload.get("ok") is not True:
                ok = False
        print(f"validate_board: {'PASS' if ok else 'FAIL'} (exit {proc.returncode})")
        if not ok:
            failures.append("validate_board")

    # 2. Orphan run scan (run-*.json files not listed in manifest.json).
    print("== orphan run scan ==")
    orphan_ok = True
    orphans: list[Path] = []
    try:
        manifest = _load_json(paths["manifest"], "manifest")
        if not isinstance(manifest, dict) or not isinstance(manifest.get("runs"), list):
            raise CliError("manifest must be an object with a runs array")
        listed: set[Path] = set()
        for rel in manifest["runs"]:
            if not isinstance(rel, str) or not rel.strip():
                continue
            resolved = _resolve_manifest_entry(paths["data"], rel)
            if resolved is not None:
                listed.add(resolved)
        if paths["data"].is_dir():
            for candidate in sorted(paths["data"].glob("run-*.json")):
                if candidate.is_file() and candidate.resolve() not in listed:
                    orphans.append(candidate)
    except CliError as exc:
        print(f"orphan run scan: FAIL ({exc})", file=sys.stderr)
        orphan_ok = False
    if orphan_ok and orphans:
        orphan_ok = False
        print("orphan run files not listed in manifest.json:", file=sys.stderr)
        for path in orphans:
            try:
                shown = path.relative_to(root)
            except ValueError:
                shown = path
            print(f"  - {shown}", file=sys.stderr)
    if orphan_ok:
        print("orphan run scan: PASS (0 unlisted run-*.json files)")
    else:
        if not orphans:
            failures.append("orphan-runs")
        else:
            print("orphan run scan: FAIL", file=sys.stderr)
            failures.append("orphan-runs")

    # 3. report.js report + rubric summary.
    print("== report.js summary ==")
    node = _find_node()
    if node is None:
        print(
            "report.js summary: FAIL (node executable not found on PATH or fnm default)",
            file=sys.stderr,
        )
        failures.append("report.js")
    elif not paths["report_js"].is_file():
        print(f"report.js summary: FAIL (missing {paths['report_js']})", file=sys.stderr)
        failures.append("report.js")
    else:
        env = os.environ.copy()
        env["SPEEDRUN_ROOT"] = str(root)
        proc = subprocess.run(
            [node, "--input-type=module", "-e", REPORT_SUMMARY_JS],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            if proc.stdout:
                print(proc.stdout.rstrip())
            if proc.stderr:
                print(proc.stderr.rstrip(), file=sys.stderr)
            print(
                f"report.js summary: FAIL (node exit {proc.returncode})",
                file=sys.stderr,
            )
            failures.append("report.js")
        else:
            try:
                payload = json.loads(proc.stdout.strip().splitlines()[-1])
                report = payload["report"]
                score = payload["score"]
                axes = score["axes"]
                total = score["total"]
                if not isinstance(axes, dict) or not isinstance(total, (int, float)):
                    raise ValueError("scoreDataset returned an unexpected shape")
            except Exception as exc:  # noqa: BLE001 - malformed node output
                print(f"report.js summary: FAIL ({exc})", file=sys.stderr)
                failures.append("report.js")
            else:
                dataset = report.get("dataset", {})
                print(
                    "dataset: "
                    f"{dataset.get('runs')} runs · {dataset.get('categories')} categories · "
                    f"{dataset.get('variants')} variants · "
                    f"{dataset.get('variants_covered')} variants covered"
                )
                statuses = report.get("status_counts", {})
                if isinstance(statuses, dict) and statuses:
                    print(
                        "status: "
                        + " ".join(f"{key}={value}" for key, value in statuses.items())
                    )
                qualification = report.get("qualification", {})
                if isinstance(qualification, dict) and qualification:
                    print(
                        "qualification: "
                        + " ".join(
                            f"{key}={value}" for key, value in qualification.items()
                        )
                    )
                ceiling = report.get("api_ceiling", {})
                if isinstance(ceiling, dict) and ceiling:
                    print(
                        "api ceiling: "
                        f"${ceiling.get('ceiling_usd')} within={ceiling.get('within')} "
                        f"legacy_over={ceiling.get('legacy_over')} "
                        f"over_unflagged={ceiling.get('over_unflagged')}"
                    )
                print(f"rubric total: {total}")
                ordered_axes = [axis for axis in AXIS_ORDER if axis in axes]
                ordered_axes.extend(sorted(axis for axis in axes if axis not in AXIS_ORDER))
                print(
                    "rubric axes: "
                    + " ".join(f"{axis}={axes[axis]}" for axis in ordered_axes)
                )
                print("report.js summary: PASS")

    # 4. Speedrun unittest discovery.
    print("== tests ==")
    if no_tests:
        print("tests: SKIP (--no-tests)")
    elif not paths["tests"].is_dir():
        print(f"tests: FAIL (missing directory {paths['tests']})", file=sys.stderr)
        failures.append("tests")
    else:
        cmd = [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_speedrun*.py",
        ]
        print("command: python3 -m unittest discover -s tests -p 'test_speedrun*.py'")
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        combined = (proc.stdout or "") + (proc.stderr or "")
        if combined.strip():
            print(combined.rstrip())
        ok = proc.returncode == 0
        print(f"tests: {'PASS' if ok else 'FAIL'} (exit {proc.returncode})")
        if not ok:
            failures.append("tests")

    if failures:
        print(f"check: FAIL ({len(failures)} failed: {', '.join(failures)})")
        return 1
    print("check: PASS")
    return 0


def cmd_preview(root: Path, port: int = 0) -> int:
    paths = _paths(root)
    speedrun_dir = paths["speedrun"]
    if not (speedrun_dir / "index.html").is_file():
        raise CliError(f"index.html not found under {speedrun_dir}")
    if port < 0 or port > 65535:
        raise CliError(f"--port must be between 0 and 65535, got {port}")

    class PreviewHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write("preview: " + (fmt % args) + "\n")

    handler = functools.partial(PreviewHandler, directory=str(speedrun_dir))
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError as exc:
        raise CliError(f"cannot bind 127.0.0.1:{port}: {exc}") from None

    actual_port = server.server_address[1]

    def _stop(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _stop)
    except (ValueError, OSError):
        pass

    print(f"http://127.0.0.1:{actual_port}/index.html", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("preview: stopped", file=sys.stderr, flush=True)
    finally:
        server.server_close()
    return 0


def _resolve_new_run_file(paths: dict[str, Path], raw: str) -> Path:
    speedrun_dir = paths["speedrun"].resolve()
    candidate_path = Path(raw).expanduser()
    candidates: list[Path] = []
    if candidate_path.is_absolute():
        candidates.append(candidate_path)
    else:
        candidates.extend(
            [
                Path.cwd() / candidate_path,
                paths["root"] / candidate_path,
            ]
        )
        if len(candidate_path.parts) == 1:
            candidates.append(paths["data"] / candidate_path)
        else:
            candidates.append(speedrun_dir / candidate_path)
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved == speedrun_dir or speedrun_dir in resolved.parents:
            return resolved
    raise CliError(
        f"--file must resolve inside the speedrun directory ({speedrun_dir}): {raw!r}"
    )


def _run_skeleton(run_id: str, category: str, variant: str, title: str) -> dict:
    return {
        "id": run_id,
        "title": title,
        "provider": "*",
        "category": category,
        "category_variant": variant,
        "budget_usd": None,
        "status": None,
        "standard_metrics": {field: None for field in STANDARD_METRIC_FIELDS},
    }


def cmd_new_run(
    root: Path,
    *,
    run_id: str,
    category: str,
    variant: str,
    file: str | None = None,
    title: str | None = None,
) -> int:
    paths = _paths(root)
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
        raise CliError(
            f"invalid run id {run_id!r}: must match {RUN_ID_RE.pattern} (safe file name)"
        )

    taxonomy = _load_json(paths["taxonomy"], "taxonomy")
    if not isinstance(taxonomy, dict) or not isinstance(taxonomy.get("categories"), dict):
        raise CliError("taxonomy must contain a categories object")
    category_meta = taxonomy["categories"].get(category)
    if not isinstance(category_meta, dict):
        raise CliError(f"unknown category {category!r}")
    if category_meta.get("status") != "active":
        raise CliError(
            f"category {category!r} is {category_meta.get('status')!r}; "
            "runs require an active category"
        )
    variants = category_meta.get("variants")
    if not isinstance(variants, dict) or not isinstance(variants.get(variant), dict):
        raise CliError(f"unknown category_variant {variant!r} for category {category!r}")
    if variants[variant].get("status") != "active":
        raise CliError(
            f"variant {category}/{variant} is {variants[variant].get('status')!r}; "
            "runs require an active variant"
        )

    manifest = _load_json(paths["manifest"], "manifest")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("runs"), list):
        raise CliError("manifest must be an object with a runs array")
    runs_entries = manifest["runs"]

    speedrun_dir = paths["speedrun"].resolve()
    if file is not None:
        output_path = _resolve_new_run_file(paths, file)
    else:
        output_path = (paths["data"] / f"run-{run_id}.json").resolve()
    if output_path == speedrun_dir or speedrun_dir not in output_path.parents:
        raise CliError(
            f"output path must resolve inside the speedrun directory ({speedrun_dir}): {output_path}"
        )
    if output_path.suffix != ".json":
        raise CliError(f"run file must use a .json extension: {output_path}")
    if not output_path.parent.is_dir():
        raise CliError(f"output directory does not exist: {output_path.parent}")
    manifest_rel = output_path.relative_to(speedrun_dir).as_posix()

    listed_resolved: set[Path] = set()
    listed_rel: set[str] = set()
    existing_files: list[Path] = []
    for entry in runs_entries:
        if not isinstance(entry, str) or not entry.strip():
            continue
        listed_rel.add(_normalized_manifest_rel(paths["data"], entry))
        resolved = _resolve_manifest_entry(paths["data"], entry)
        if resolved is not None:
            listed_resolved.add(resolved)
            existing_files.append(resolved)
    if paths["data"].is_dir():
        existing_files.extend(
            path for path in paths["data"].glob("run-*.json") if path.is_file()
        )

    if (
        output_path in listed_resolved
        or manifest_rel in listed_rel
        or manifest_rel in runs_entries
    ):
        raise CliError(f"run path already listed in manifest: {manifest_rel}")
    if output_path.exists():
        raise CliError(f"refusing to overwrite existing file: {output_path}")

    seen: set[Path] = set()
    for existing in existing_files:
        resolved = existing.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            data = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("id") == run_id:
            raise CliError(f"duplicate run id {run_id!r} already used by {resolved}")

    skeleton = _run_skeleton(
        run_id, category, variant, title if title is not None else run_id
    )
    try:
        with output_path.open("x", encoding="utf-8") as handle:
            json.dump(skeleton, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except FileExistsError:
        raise CliError(f"refusing to overwrite existing file: {output_path}") from None
    except OSError as exc:
        raise CliError(f"cannot write {output_path}: {exc}") from None

    updated_manifest = copy.deepcopy(manifest)
    updated_manifest["runs"].append(manifest_rel)
    try:
        _write_json_atomic(paths["manifest"], updated_manifest, indent=4)
    except Exception as exc:  # noqa: BLE001 - roll back new run file
        try:
            output_path.unlink()
        except OSError:
            pass
        raise CliError(f"cannot update manifest {paths['manifest']}: {exc}") from None

    print(f"created {output_path}")
    print(f"appended {manifest_rel} to {paths['manifest']}")
    print(
        "note: standard_metrics are all null placeholders; "
        "validate_board will fail until real values are filled in"
    )
    return 0


def cmd_new_category(
    root: Path,
    *,
    slug: str,
    label: str,
    description: str,
    status: str = "proposed",
) -> int:
    paths = _paths(root)
    taxonomy = _load_json(paths["taxonomy"], "taxonomy")
    if not isinstance(taxonomy, dict) or not isinstance(taxonomy.get("categories"), dict):
        raise CliError("taxonomy must contain a categories object")
    if slug in _all_taxonomy_names(taxonomy):
        raise CliError(
            f"duplicate slug {slug!r}: already used by a category, variant, or alias"
        )

    candidate = copy.deepcopy(taxonomy)
    order = _max_order(candidate["categories"]) + 10
    candidate["categories"][slug] = {
        "label": label,
        "description": description,
        "order": order,
        "status": status,
        "aliases": [],
        "variants": {},
    }
    errors = _validate_taxonomy_candidate(paths, candidate)
    errors.extend(_dataset_lifecycle_errors(paths, candidate, slug))
    if errors:
        print("taxonomy validation failed; no changes written:", file=sys.stderr)
        _print_errors(errors)
        return 1

    try:
        _write_json_atomic(paths["taxonomy"], candidate, indent=2)
    except OSError as exc:
        raise CliError(f"cannot write taxonomy {paths['taxonomy']}: {exc}") from None
    print(
        f"created category {slug!r} (order {order}, status {status}) in {paths['taxonomy']}"
    )
    return 0


def cmd_new_variant(
    root: Path,
    *,
    category: str,
    slug: str,
    label: str,
    description: str,
    status: str = "proposed",
) -> int:
    paths = _paths(root)
    taxonomy = _load_json(paths["taxonomy"], "taxonomy")
    if not isinstance(taxonomy, dict) or not isinstance(taxonomy.get("categories"), dict):
        raise CliError("taxonomy must contain a categories object")
    category_meta = taxonomy["categories"].get(category)
    if not isinstance(category_meta, dict):
        raise CliError(f"unknown category {category!r}")
    if slug in _all_taxonomy_names(taxonomy):
        raise CliError(
            f"duplicate slug {slug!r}: already used by a category, variant, or alias"
        )
    variants = category_meta.get("variants")
    if not isinstance(variants, dict):
        raise CliError(f"category {category!r} has no variants object")

    candidate = copy.deepcopy(taxonomy)
    order = _max_order(variants) + 10
    candidate["categories"][category]["variants"][slug] = {
        "label": label,
        "description": description,
        "order": order,
        "status": status,
        "aliases": [],
    }
    errors = _validate_taxonomy_candidate(paths, candidate)
    errors.extend(_dataset_lifecycle_errors(paths, candidate, category, slug))
    if errors:
        print("taxonomy validation failed; no changes written:", file=sys.stderr)
        _print_errors(errors)
        return 1

    try:
        _write_json_atomic(paths["taxonomy"], candidate, indent=2)
    except OSError as exc:
        raise CliError(f"cannot write taxonomy {paths['taxonomy']}: {exc}") from None
    print(
        f"created variant {category}/{slug} (order {order}, status {status}) in {paths['taxonomy']}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="speedrun_dev.py",
        description="Token Speedrun authoring, validation and preview helper (stdlib only).",
    )
    parser.add_argument(
        "--root",
        help="repository root (defaults to the repo containing this script)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate dataset, scan orphans, summarize report, run tests")
    check.add_argument(
        "--no-tests",
        action="store_true",
        help="skip unittest discovery of tests/test_speedrun*.py",
    )

    preview = sub.add_parser("preview", help="serve speedrun/ over HTTP for local preview")
    preview.add_argument(
        "--port",
        type=int,
        default=0,
        help="port to bind on 127.0.0.1 (0 picks a free port)",
    )

    new_run = sub.add_parser("new-run", help="create a null-filled run skeleton and append it to manifest")
    new_run.add_argument("--id", required=True)
    new_run.add_argument("--category", required=True)
    new_run.add_argument("--variant", required=True)
    new_run.add_argument("--file", help="optional output path (defaults to speedrun/data/run-<id>.json)")
    new_run.add_argument("--title", help="optional run title (defaults to the id)")

    new_category = sub.add_parser("new-category", help="append a proposed category to categories.json")
    new_category.add_argument("--slug", required=True)
    new_category.add_argument("--label", required=True)
    new_category.add_argument("--description", required=True)
    new_category.add_argument(
        "--status",
        default="proposed",
        choices=("active", "proposed", "deprecated"),
    )

    new_variant = sub.add_parser("new-variant", help="append a proposed variant to a category")
    new_variant.add_argument("--category", required=True)
    new_variant.add_argument("--slug", required=True)
    new_variant.add_argument("--label", required=True)
    new_variant.add_argument("--description", required=True)
    new_variant.add_argument(
        "--status",
        default="proposed",
        choices=("active", "proposed", "deprecated"),
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = (
        Path(args.root).expanduser().resolve() if args.root else DEFAULT_REPO_ROOT
    )
    try:
        if args.command == "check":
            return cmd_check(root, no_tests=args.no_tests)
        if args.command == "preview":
            return cmd_preview(root, port=args.port)
        if args.command == "new-run":
            return cmd_new_run(
                root,
                run_id=args.id,
                category=args.category,
                variant=args.variant,
                file=args.file,
                title=args.title,
            )
        if args.command == "new-category":
            return cmd_new_category(
                root,
                slug=args.slug,
                label=args.label,
                description=args.description,
                status=args.status,
            )
        if args.command == "new-variant":
            return cmd_new_variant(
                root,
                category=args.category,
                slug=args.slug,
                label=args.label,
                description=args.description,
                status=args.status,
            )
        parser.error(f"unknown command {args.command!r}")
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
