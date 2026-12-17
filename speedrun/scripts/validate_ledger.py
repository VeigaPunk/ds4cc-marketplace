#!/usr/bin/env python3
"""Validate the Token Speedrun recursive-improvement ledger.

Usage:
    python3 speedrun/scripts/validate_ledger.py \
        --ledger speedrun/data/improvement-ledger.jsonl \
        --base speedrun/data --taxonomy speedrun/data/categories.json

Zero third-party dependencies. The validator checks the append-only JSONL schema,
contiguous sequence numbers, unique candidates, baseline/promote decisions, dates,
finite totals, exact 7-axis weights summing to 100, axes/total agreement, blocking
errors, strict total improvement, axis non-regression for the recursive-improvement
gate, and parity of the latest entry with the live dataset score computed by
`speedrun/report.js::scoreDataset` via Node. Prints a JSON summary and exits 0 when
valid, 1 otherwise.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

AXES = (
    "honesty",
    "completeness",
    "consistency",
    "compatibility",
    "ux",
    "tests",
    "docs",
)
AXIS_SET = set(AXES)
DEFAULT_WEIGHTS = {
    "honesty": 20,
    "completeness": 15,
    "consistency": 15,
    "compatibility": 15,
    "ux": 15,
    "tests": 12,
    "docs": 8,
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
EPSILON = 1e-9

LIVE_SCORE_JS = r"""
import fs from "node:fs";
import { pathToFileURL } from "node:url";

const reportModule = await import(pathToFileURL(process.env.LEDGER_REPORT_JS).href);
const manifest = JSON.parse(fs.readFileSync(process.env.LEDGER_MANIFEST_PATH, "utf8"));
const taxonomy = JSON.parse(fs.readFileSync(process.env.LEDGER_TAXONOMY_PATH, "utf8"));
const runs = JSON.parse(process.env.LEDGER_RUN_PATHS).map((runPath) =>
  JSON.parse(fs.readFileSync(runPath, "utf8"))
).filter(
  (run) =>
    run &&
    typeof run === "object" &&
    !Array.isArray(run) &&
    typeof run.id === "string" &&
    run.id.length > 0
);
const score = reportModule.scoreDataset(
  runs,
  taxonomy,
  manifest,
  reportModule.DEFAULT_WEIGHTS
);
console.log(JSON.stringify(score));
"""


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _is_blocking_errors(entry: dict[str, Any]) -> bool:
    if "errors" not in entry:
        return False
    errors = entry["errors"]
    if isinstance(errors, bool):
        return errors
    if _is_number(errors):
        return errors > 0
    if isinstance(errors, list):
        return len(errors) > 0
    return False


def _js_round_score(value: float) -> float:
    """Mirror speedrun/report.js::roundScore (Math.round(x * 100) / 100)."""
    if not math.isfinite(value):
        return 0.0
    clamped = min(100.0, max(0.0, float(value)))
    return math.floor(clamped * 100.0 + 0.5) / 100.0


def _expected_total(axes: dict[str, Any], weights: dict[str, Any]) -> float:
    weighted = 0.0
    weight_sum = 0.0
    for axis in AXES:
        weight = float(weights[axis])
        if weight > 0:
            weighted += float(axes[axis]) * weight
            weight_sum += weight
    return _js_round_score(weighted / weight_sum) if weight_sum > 0 else 0.0


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or not DATE_RE.match(value):
        return False
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def parse_ledger_text(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse JSONL text into entry objects, reporting malformed lines."""
    errors: list[str] = []
    if text.startswith("\ufeff"):
        errors.append("ledger: UTF-8 BOM is not allowed")
        text = text[1:]
    lines = text.splitlines()
    entries: list[dict[str, Any]] = []
    for index, line in enumerate(lines, start=1):
        if not line.strip():
            errors.append(f"line {index}: empty line is not allowed")
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"line {index}: invalid JSON ({exc.msg})")
            continue
        if not isinstance(parsed, dict) or isinstance(parsed, list):
            errors.append(f"line {index}: entry must be a JSON object")
            continue
        entries.append(parsed)
    if not lines:
        errors.append("ledger: file is empty")
    return entries, errors


def validate_entries(
    entries: list[dict[str, Any]],
    live_score: dict[str, Any] | None = None,
) -> list[str]:
    """Validate parsed ledger entries; optionally check latest against live score."""
    errors: list[str] = []
    if not entries:
        return ["ledger: must contain at least one entry"]

    seen_candidates: set[str] = set()
    previous: dict[str, Any] | None = None

    for index, entry in enumerate(entries, start=1):
        label = f"seq {index}"
        if not isinstance(entry, dict):
            errors.append(f"{label}: entry must be a JSON object")
            previous = None
            continue

        if "seq" not in entry:
            errors.append(f"{label}: missing seq")
        else:
            seq = entry["seq"]
            if not isinstance(seq, int) or isinstance(seq, bool):
                errors.append(f"{label}: seq must be an integer")
            elif seq != index:
                errors.append(f"{label}: seq must be contiguous and equal to line number {index} (got {seq})")

        if "candidate" not in entry or not isinstance(entry.get("candidate"), str) or not entry["candidate"].strip():
            errors.append(f"{label}: candidate must be a non-empty string")
        else:
            candidate = entry["candidate"]
            if candidate in seen_candidates:
                errors.append(f"{label}: duplicate candidate '{candidate}'")
            seen_candidates.add(candidate)

        decision = entry.get("decision")
        if index == 1:
            if decision != "baseline":
                errors.append(f"{label}: first entry decision must be 'baseline'")
        else:
            if decision == "baseline":
                errors.append(f"{label}: baseline decision is only allowed on the first entry")
            elif decision != "promote":
                errors.append(f"{label}: decision must be 'promote' after the baseline (got {decision!r})")

        if "date" not in entry:
            errors.append(f"{label}: missing date")
        elif not _valid_date(entry["date"]):
            errors.append(f"{label}: date must be a valid YYYY-MM-DD date")

        total = entry.get("total")
        total_ok = _is_number(total) and 0 <= total <= 100
        if not total_ok:
            errors.append(f"{label}: total must be a finite number in [0, 100]")
        else:
            decimal_total = Decimal(str(total))
            if decimal_total != decimal_total.quantize(Decimal("0.01")):
                errors.append(f"{label}: total must be rounded to at most 2 decimal places")

        weights = entry.get("weights")
        weights_ok = False
        if not isinstance(weights, dict):
            errors.append(f"{label}: weights must be an object with the 7 axes")
        else:
            keys = set(weights.keys())
            if keys != AXIS_SET:
                errors.append(
                    f"{label}: weights must have exactly the 7 axes "
                    f"({', '.join(AXES)}); missing={sorted(AXIS_SET - keys)} extra={sorted(keys - AXIS_SET)}"
                )
            else:
                bad = [
                    axis
                    for axis in AXES
                    if not _is_number(weights[axis]) or weights[axis] < 0
                ]
                if bad:
                    errors.append(
                        f"{label}: weights must be finite non-negative numbers (bad: {', '.join(bad)})"
                    )
                else:
                    weight_sum = sum(Decimal(str(weights[axis])) for axis in AXES)
                    if weight_sum != Decimal("100"):
                        errors.append(f"{label}: weights must sum to 100 (got {weight_sum})")
                    else:
                        weights_ok = True

        axes = entry.get("axes")
        axes_ok = False
        if "axes" not in entry:
            errors.append(f"{label}: missing axes")
        elif index == 1:
            if axes is not None:
                errors.append(f"{label}: baseline axes must be null")
        elif axes is None:
            errors.append(f"{label}: axes are required for promote entries")
        elif not isinstance(axes, dict):
            errors.append(f"{label}: axes must be an object with the 7 axes")
        else:
            keys = set(axes.keys())
            if keys != AXIS_SET:
                errors.append(
                    f"{label}: axes must have exactly the 7 axes "
                    f"({', '.join(AXES)}); missing={sorted(AXIS_SET - keys)} extra={sorted(keys - AXIS_SET)}"
                )
            else:
                bad = [
                    axis
                    for axis in AXES
                    if not _is_number(axes[axis]) or not (0 <= axes[axis] <= 100)
                ]
                if bad:
                    errors.append(
                        f"{label}: axes must be finite numbers in [0, 100] (bad: {', '.join(bad)})"
                    )
                else:
                    axes_ok = True
                    if weights_ok and total_ok:
                        expected = _expected_total(axes, weights)
                        if abs(float(total) - expected) > EPSILON:
                            errors.append(
                                f"{label}: total {total} does not match weighted axes total {expected:.2f}"
                            )

        if "errors" in entry and _is_blocking_errors(entry):
            errors.append(f"{label}: errors must not be blocking")

        if "commit" in entry and entry["commit"] is not None:
            commit = entry["commit"]
            if not isinstance(commit, str) or not COMMIT_RE.match(commit):
                errors.append(f"{label}: commit must be 7-40 lowercase hex characters")

        if previous is not None:
            prev_total = previous.get("total")
            if total_ok and _is_number(prev_total) and total <= prev_total:
                errors.append(
                    f"{label}: total must strictly increase over seq {index - 1} "
                    f"({prev_total} -> {total})"
                )
            prev_axes = previous.get("axes")
            if axes_ok and isinstance(prev_axes, dict):
                for axis in AXES:
                    before = prev_axes.get(axis)
                    if not _is_number(before):
                        continue
                    after = axes.get(axis)
                    if not _is_number(after):
                        errors.append(
                            f"{label}: axis '{axis}' missing or non-numeric; cannot regress from {before}"
                        )
                    elif after < before - EPSILON:
                        errors.append(
                            f"{label}: axis '{axis}' regressed from {before} to {after}"
                        )

        previous = entry

    if live_score is not None:
        latest = entries[-1]
        if isinstance(latest, dict):
            live_total = live_score.get("total") if isinstance(live_score, dict) else None
            live_axes = live_score.get("axes") if isinstance(live_score, dict) else None
            entry_total = latest.get("total")
            if not _is_number(live_total):
                errors.append("live score: missing finite total from report.js")
            elif not _is_number(entry_total) or abs(entry_total - live_total) > EPSILON:
                errors.append(
                    f"live score: latest total {entry_total} does not match live dataset score {live_total}"
                )
            entry_axes = latest.get("axes")
            if not isinstance(live_axes, dict):
                errors.append("live score: missing axes object from report.js")
            elif not isinstance(entry_axes, dict):
                errors.append("live score: latest ledger entry axes must match live dataset axes")
            else:
                if set(entry_axes.keys()) != set(live_axes.keys()):
                    errors.append(
                        f"live score: latest ledger axes keys {sorted(entry_axes.keys())} "
                        f"do not match live axes keys {sorted(live_axes.keys())}"
                    )
                else:
                    for axis in sorted(live_axes.keys()):
                        live_value = live_axes[axis]
                        entry_value = entry_axes[axis]
                        if not _is_number(live_value) or not _is_number(entry_value):
                            errors.append(f"live score: axis '{axis}' is not numeric")
                        elif abs(entry_value - live_value) > EPSILON:
                            errors.append(
                                f"live score: latest '{axis}' axis {entry_value} does not match live score {live_value}"
                            )
    return errors


def find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    fnm = Path.home() / ".local" / "share" / "fnm" / "aliases" / "default" / "bin" / "node"
    if fnm.is_file():
        return str(fnm)
    return None


def _resolve_run_path(base: Path, rel: str) -> Path:
    for candidate in (base / rel, base.parent / rel):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"run path not found: {rel}")


def load_live_score(
    base: Path,
    taxonomy: Path,
    report_js: Path | None = None,
    node: str | None = None,
) -> dict[str, Any]:
    """Compute the live dataset score with Node and speedrun/report.js."""
    base = Path(base).resolve()
    manifest_path = base / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest not found: {manifest_path}")
    taxonomy_path = Path(taxonomy).resolve()
    if not taxonomy_path.is_file():
        raise FileNotFoundError(f"taxonomy not found: {taxonomy_path}")
    if report_js is None:
        report_js = Path(__file__).resolve().parents[1] / "report.js"
    report_js = Path(report_js).resolve()
    if not report_js.is_file():
        raise FileNotFoundError(f"report.js not found: {report_js}")
    node_bin = node or find_node()
    if not node_bin:
        raise FileNotFoundError(
            "node executable not found in PATH or ~/.local/share/fnm/aliases/default/bin/node"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw_runs = manifest.get("runs") if isinstance(manifest, dict) else None
    if not isinstance(raw_runs, list):
        raise ValueError("manifest.json must contain a runs array")
    run_paths = [str(_resolve_run_path(base, rel)) for rel in raw_runs]
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", LIVE_SCORE_JS],
        capture_output=True,
        text=True,
        check=False,
        env={
            **os.environ,
            "LEDGER_REPORT_JS": str(report_js),
            "LEDGER_MANIFEST_PATH": str(manifest_path),
            "LEDGER_TAXONOMY_PATH": str(taxonomy_path),
            "LEDGER_RUN_PATHS": json.dumps(run_paths),
        },
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"node live score failed ({proc.returncode}): {proc.stdout}{proc.stderr}".strip()
        )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("node live score produced no output")
    score = json.loads(lines[-1])
    if not isinstance(score, dict):
        raise ValueError("node live score must be a JSON object")
    return score


def summary_payload(
    ledger_path: Path,
    entries: list[dict[str, Any]],
    errors: list[str],
    live_score: dict[str, Any] | None,
) -> dict[str, Any]:
    latest = entries[-1] if entries else None
    baseline = entries[0] if entries else None

    def pick(entry: dict[str, Any] | None, keys: tuple[str, ...]) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        return {key: entry.get(key) for key in keys if key in entry}

    baseline_total = baseline.get("total") if isinstance(baseline, dict) else None
    latest_total = latest.get("total") if isinstance(latest, dict) else None
    live_total = live_score.get("total") if isinstance(live_score, dict) else None
    return {
        "ok": not errors,
        "ledger": str(ledger_path),
        "entries": len(entries),
        "summary": {
            "entries": len(entries),
            "baseline_total": baseline_total,
            "latest_total": latest_total,
            "live_total": live_total,
            "errors": len(errors),
        },
        "baseline": pick(baseline, ("seq", "candidate", "decision", "date", "total", "axes")),
        "latest": pick(latest, ("seq", "candidate", "decision", "date", "total", "axes", "commit")),
        "live": (
            {"total": live_score.get("total"), "axes": live_score.get("axes")}
            if isinstance(live_score, dict)
            else None
        ),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Validate the Token Speedrun improvement ledger against the dataset score."
    )
    parser.add_argument(
        "--ledger",
        default=str(repo_root / "speedrun" / "data" / "improvement-ledger.jsonl"),
        help="path to improvement-ledger.jsonl",
    )
    parser.add_argument(
        "--base",
        default=str(repo_root / "speedrun" / "data"),
        help="directory containing manifest.json and run JSON files",
    )
    parser.add_argument(
        "--taxonomy",
        default=str(repo_root / "speedrun" / "data" / "categories.json"),
        help="path to categories.json taxonomy",
    )
    args = parser.parse_args(argv)
    ledger_path = Path(args.ledger)
    entries: list[dict[str, Any]] = []
    errors: list[str] = []
    live_score: dict[str, Any] | None = None
    try:
        text = ledger_path.read_text(encoding="utf-8")
    except OSError as exc:
        payload = summary_payload(ledger_path, [], [f"ledger: cannot read file ({exc})"], None)
        print(json.dumps(payload, indent=2))
        return 1
    entries, parse_errors = parse_ledger_text(text)
    errors.extend(parse_errors)
    try:
        live_score = load_live_score(Path(args.base), Path(args.taxonomy))
    except Exception as exc:  # noqa: BLE001 - report as validator error
        errors.append(f"live score: {exc}")
    if entries or not parse_errors:
        errors.extend(validate_entries(entries, live_score))
    payload = summary_payload(ledger_path, entries, errors, live_score)
    print(json.dumps(payload, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
