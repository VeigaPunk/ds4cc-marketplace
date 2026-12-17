#!/usr/bin/env python3
"""Validate a Token Speedrun dataset against the frozen metrics & taxonomy contract.

Usage:
    python3 speedrun/scripts/validate_board.py \
        --base speedrun/data --taxonomy speedrun/data/categories.json

Zero third-party dependencies. Prints a JSON summary/errors document and exits 0 when
valid, 1 otherwise. The same functions accept any compatible dataset directory (for
example the reference fixture dataset).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SLUG_RE = re.compile(r"^[a-z][a-z0-9-]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROVIDER_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
PROVIDER_STOPWORDS = {
    "api",
    "bot",
    "cloud",
    "free",
    "labs",
    "model",
    "oauth",
    "plan",
    "studio",
    "systems",
    "tier",
    "token",
}
# Brand names that must never enter provider-agnostic taxonomy/metric vocabulary,
# even when a dataset's run records use the provider wildcard "*".
PROVIDER_BRAND_DENYLIST = {
    "alibaba",
    "amazon",
    "anthropic",
    "anysphere",
    "aws",
    "azure",
    "chatgpt",
    "claude",
    "codex",
    "cohere",
    "copilot",
    "cursor",
    "deepseek",
    "devin",
    "gemini",
    "google",
    "gpt",
    "grok",
    "kimi",
    "llama",
    "microsoft",
    "minimax",
    "mistral",
    "moonshot",
    "nvidia",
    "openai",
    "opencode",
    "openrouter",
    "perplexity",
    "qwen",
    "supergrok",
    "swe",
    "windsurf",
    "xai",
    "zhipu",
}

REQUIRED_FIELDS = (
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
API_RUN_CEILING_USD = 200
STATUSES = {"closed", "live", "announced"}
TAXONOMY_STATUSES = {"active", "proposed", "deprecated"}
DEPRECATION_FIELDS = ("deprecated_at", "deprecation_reason", "replaced_by")
FIXTURE_SCHEMA = "speedrun.fixtures/1"
CANONICAL_QUALIFICATION_RULE = (
    "A run qualifies only when its subscription was granted by the platform "
    "itself — not gifted, borrowed, shared, or token-abused."
)


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _enum_ok(value: Any, allowed: set[str]) -> bool:
    return isinstance(value, str) and value in allowed


def _normalize_ws(value: str) -> str:
    return " ".join(value.split())


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or not DATE_RE.match(value):
        return False
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_nullable_number(
    errors: list[str],
    run_id: str,
    name: str,
    value: Any,
    *,
    minimum: float | None = None,
    exclusive_min: float | None = None,
    maximum: float | None = None,
) -> None:
    if value is None:
        return
    if not _is_number(value):
        errors.append(f"{run_id}: {name} must be a number or null")
        return
    if minimum is not None and value < minimum:
        errors.append(f"{run_id}: {name} {value!r} < {minimum}")
    if exclusive_min is not None and value <= exclusive_min:
        errors.append(f"{run_id}: {name} {value!r} <= {exclusive_min}")
    if maximum is not None and value > maximum:
        errors.append(f"{run_id}: {name} {value!r} > {maximum}")


def _check_slug(errors: list[str], prefix: str, slug: Any) -> None:
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        errors.append(f"{prefix}: slug {slug!r} must match {SLUG_RE.pattern}")


def _check_entry_meta(
    errors: list[str],
    prefix: str,
    meta: dict,
    *,
    level: str,
    own_slug: str,
    sibling_slugs: set[str],
) -> None:
    for key in ("label", "description"):
        if not _is_nonempty_str(meta.get(key)):
            errors.append(f"{prefix}: missing {key}")
    order = meta.get("order")
    if not isinstance(order, int) or isinstance(order, bool) or order < 0:
        errors.append(f"{prefix}: order must be a non-negative integer")
    status = meta.get("status")
    if not _enum_ok(status, TAXONOMY_STATUSES):
        errors.append(
            f"{prefix}: status {status!r} not in {sorted(TAXONOMY_STATUSES)}"
        )
    aliases = meta.get("aliases")
    if not isinstance(aliases, list):
        errors.append(f"{prefix}: aliases must be a list")
    else:
        for alias in aliases:
            if not isinstance(alias, str) or not SLUG_RE.match(alias):
                errors.append(f"{prefix}: alias {alias!r} is not a valid slug")

    if status == "deprecated":
        if not _valid_date(meta.get("deprecated_at")):
            errors.append(
                f"{prefix}: deprecated requires deprecated_at (YYYY-MM-DD)"
            )
        if not _is_nonempty_str(meta.get("deprecation_reason")):
            errors.append(f"{prefix}: deprecated requires deprecation_reason")
        replaced_by = meta.get("replaced_by")
        if replaced_by is not None:
            if not isinstance(replaced_by, str) or replaced_by == own_slug:
                errors.append(
                    f"{prefix}: replaced_by must name a different sibling {level} slug"
                )
            elif replaced_by not in sibling_slugs:
                errors.append(
                    f"{prefix}: replaced_by {replaced_by!r} not found among {level} slugs"
                )
    else:
        for field in DEPRECATION_FIELDS:
            if field in meta:
                errors.append(
                    f"{prefix}: {field} is only allowed when status is deprecated"
                )


def validate_taxonomy(taxonomy: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(taxonomy, dict):
        return ["taxonomy: must be a JSON object"]
    if taxonomy.get("schema") != "speedrun.categories/1":
        errors.append("taxonomy: schema must be 'speedrun.categories/1'")
    if taxonomy.get("provider") != "*":
        errors.append("taxonomy: top-level provider must be the wildcard '*'")
    qualification = taxonomy.get("qualification")
    if not _is_nonempty_str(qualification):
        errors.append("taxonomy: qualification rule is required")
    elif _normalize_ws(qualification) != CANONICAL_QUALIFICATION_RULE:
        errors.append(
            "taxonomy: qualification rule must equal the canonical rule "
            "(platform-granted only, not gifted, borrowed, shared, or token-abused)"
        )

    categories = taxonomy.get("categories")
    if not isinstance(categories, dict) or not categories:
        errors.append("taxonomy: missing non-empty categories")
        return errors
    if len(categories) < 6:
        errors.append(
            f"taxonomy: at least 6 categories required, found {len(categories)}"
        )

    namespaces: set[str] = set()
    for cat, meta in categories.items():
        _check_slug(errors, "taxonomy", cat)
        if cat in namespaces:
            errors.append(f"taxonomy: duplicate slug/alias {cat!r}")
        namespaces.add(cat)
        if not isinstance(meta, dict):
            errors.append(f"taxonomy: category {cat!r} must be an object")
            continue
        variants = meta.get("variants")
        if not isinstance(variants, dict):
            errors.append(f"taxonomy: category {cat!r} variants must be an object")
            variants = {}
        sibling_variants = set(variants)
        for variant, vmeta in variants.items():
            prefix = f"taxonomy: variant {cat}/{variant}"
            _check_slug(errors, prefix, variant)
            if variant in namespaces:
                errors.append(f"taxonomy: duplicate slug/alias {variant!r}")
            namespaces.add(variant)
            if not isinstance(vmeta, dict):
                errors.append(f"{prefix}: must be an object")
                continue
            aliases = vmeta.get("aliases")
            if isinstance(aliases, list):
                for alias in aliases:
                    if isinstance(alias, str) and alias in namespaces:
                        errors.append(f"taxonomy: duplicate slug/alias {alias!r}")
                    if isinstance(alias, str):
                        namespaces.add(alias)
            _check_entry_meta(
                errors,
                prefix,
                vmeta,
                level="variant",
                own_slug=variant,
                sibling_slugs=sibling_variants,
            )
        cat_aliases = meta.get("aliases")
        if isinstance(cat_aliases, list):
            for alias in cat_aliases:
                if isinstance(alias, str) and alias in namespaces:
                    errors.append(f"taxonomy: duplicate slug/alias {alias!r}")
                if isinstance(alias, str):
                    namespaces.add(alias)
        _check_entry_meta(
            errors,
            f"taxonomy: category {cat}",
            meta,
            level="category",
            own_slug=cat,
            sibling_slugs=set(categories),
        )
    return errors


def provider_brand_tokens(runs: list[dict]) -> set[str]:
    tokens: set[str] = set()
    for run in runs:
        provider = run.get("provider") if isinstance(run, dict) else None
        if not isinstance(provider, str):
            continue
        for raw in PROVIDER_TOKEN_SPLIT_RE.split(provider.lower()):
            if len(raw) >= 3 and raw not in PROVIDER_STOPWORDS:
                tokens.add(raw)
    return tokens


def _iter_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)


def _token_in_text(token: str, text: str) -> bool:
    token = token.lower()
    lowered = text.lower()
    if len(token) >= 4:
        return token in lowered
    return (
        re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", lowered)
        is not None
    )


def provider_vocabulary_errors(taxonomy: Any, runs: list[dict]) -> list[str]:
    tokens = provider_brand_tokens(runs) | PROVIDER_BRAND_DENYLIST
    errors: list[str] = []
    for text in _iter_strings(taxonomy):
        for token in sorted(tokens):
            if _token_in_text(token, text):
                errors.append(
                    f"taxonomy: provider brand token {token!r} is not allowed in {text!r}"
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
        for token in sorted(tokens):
            if _token_in_text(token, text):
                errors.append(
                    f"standard_metrics vocabulary: provider brand token {token!r} in {text!r}"
                )
    for run in runs:
        if not isinstance(run, dict):
            continue
        sm = run.get("standard_metrics")
        if not isinstance(sm, dict):
            continue
        run_id = run.get("id", "<missing id>")
        for key, value in sm.items():
            if not isinstance(value, str):
                continue
            for token in sorted(tokens):
                if _token_in_text(token, value):
                    errors.append(
                        f"{run_id}: standard_metrics.{key} contains provider brand token {token!r}"
                    )
    return errors


def validate_run(
    run: Any, taxonomy: Any, limits: dict | None = None
) -> list[str]:
    errors: list[str] = []
    if not isinstance(run, dict):
        return ["<run>: run record must be a JSON object"]
    run_id = str(run.get("id") or "<missing id>")
    categories = taxonomy.get("categories", {}) if isinstance(taxonomy, dict) else {}

    category = run.get("category")
    variant = run.get("category_variant")
    if not isinstance(category, str) or category not in categories:
        errors.append(f"{run_id}: unknown category {category!r}")
    else:
        cat_meta = categories.get(category)
        cat_status = cat_meta.get("status") if isinstance(cat_meta, dict) else None
        if cat_status != "active":
            errors.append(
                f"{run_id}: run must reference an active category, got {cat_status!r} for {category!r}"
            )
        variants = (
            cat_meta.get("variants", {}) if isinstance(cat_meta, dict) else {}
        )
        if not isinstance(variant, str) or variant not in variants:
            errors.append(
                f"{run_id}: unknown category_variant {variant!r} for category {category!r}"
            )
        else:
            vmeta = variants.get(variant)
            status = vmeta.get("status") if isinstance(vmeta, dict) else None
            if status == "proposed":
                errors.append(
                    f"{run_id}: run references proposed variant {category}/{variant}"
                )
            elif status != "active":
                errors.append(
                    f"{run_id}: run must reference an active variant, got {status!r} for {category}/{variant}"
                )

    sm = run.get("standard_metrics")
    if not isinstance(sm, dict):
        errors.append(f"{run_id}: missing standard_metrics object")
        return errors

    missing = [field for field in REQUIRED_FIELDS if field not in sm]
    extra = sorted(set(sm) - set(REQUIRED_FIELDS))
    if missing:
        errors.append(f"{run_id}: standard_metrics missing fields {missing}")
    if extra:
        errors.append(f"{run_id}: standard_metrics has unexpected fields {extra}")
    if missing:
        return errors

    _check_nullable_number(errors, run_id, "budget_usd", sm["budget_usd"], minimum=0)
    _check_nullable_number(
        errors, run_id, "wall_clock_hours", sm["wall_clock_hours"], minimum=0
    )
    _check_nullable_number(
        errors,
        run_id,
        "parallel_units",
        sm["parallel_units"],
        exclusive_min=0,
    )
    _check_nullable_number(
        errors,
        run_id,
        "meter_used_percent",
        sm["meter_used_percent"],
        minimum=0,
        maximum=100,
    )
    _check_nullable_number(
        errors,
        run_id,
        "meter_window_minutes",
        sm["meter_window_minutes"],
        exclusive_min=0,
    )
    _check_nullable_number(
        errors, run_id, "tokens_total", sm["tokens_total"], minimum=0
    )
    _check_nullable_number(errors, run_id, "value_usd", sm["value_usd"], minimum=0)

    def check_enum(name: str, allowed: set, nullable: bool = False) -> None:
        value = sm[name]
        if value is None and nullable:
            return
        if not isinstance(value, str) or value not in allowed:
            errors.append(
                f"{run_id}: {name} {value!r} not in {sorted(allowed)}"
            )

    check_enum("cost_basis", COST_BASIS)
    check_enum("clock_basis", CLOCK_BASIS, nullable=True)
    check_enum("mode", MODES)
    check_enum("parallel_unit_label", PARALLEL_LABELS, nullable=True)
    check_enum("meter_kind", METER_KINDS, nullable=True)
    check_enum("value_kind", VALUE_KINDS, nullable=True)
    check_enum("status", STATUSES)
    check_enum("subscription_grant_source", GRANT_SOURCES)

    granted = sm["subscription_granted"]
    source = sm["subscription_grant_source"]
    if not isinstance(granted, bool):
        errors.append(f"{run_id}: subscription_granted must be a boolean")
    if "legacy_pre_grant_rule" in run and not isinstance(
        run.get("legacy_pre_grant_rule"), bool
    ):
        errors.append(f"{run_id}: legacy_pre_grant_rule must be a boolean")
    legacy_pre = run.get("legacy_pre_grant_rule") is True
    if "not_a_grant" in run and not isinstance(run.get("not_a_grant"), bool):
        errors.append(f"{run_id}: not_a_grant must be a boolean")
    not_a_grant = run.get("not_a_grant") is True or sm.get("not_a_grant") is True

    if source == "platform":
        if granted is not True:
            errors.append(
                f"{run_id}: does not qualify — platform grant requires subscription_granted true"
            )
        if legacy_pre:
            errors.append(
                f"{run_id}: legacy_pre_grant_rule cannot be combined with a platform grant"
            )
        if not_a_grant:
            errors.append(
                f"{run_id}: not_a_grant: true contradicts a platform grant"
            )
    elif source == "gifted":
        errors.append(
            f"{run_id}: does not qualify — gifted subscriptions are always rejected"
        )
        if legacy_pre:
            errors.append(
                f"{run_id}: legacy_pre_grant_rule cannot be combined with a gifted subscription"
            )
    elif source in {"self-paid", "none"}:
        if granted is not False:
            errors.append(
                f"{run_id}: {source} runs require subscription_granted false"
            )
        if not legacy_pre:
            errors.append(
                f"{run_id}: {source} runs require legacy_pre_grant_rule true"
            )
    if legacy_pre:
        if granted is not False:
            errors.append(
                f"{run_id}: legacy_pre_grant_rule requires subscription_granted false"
            )
        if source not in {"self-paid", "none"}:
            errors.append(
                f"{run_id}: legacy_pre_grant_rule requires subscription_grant_source self-paid or none, got {source!r}"
            )
    if not _is_nonempty_str(sm["parallelization"]):
        errors.append(f"{run_id}: parallelization must be a non-empty string")

    if (sm["wall_clock_hours"] is None) != (sm["clock_basis"] is None):
        errors.append(
            f"{run_id}: wall_clock_hours and clock_basis must be null together"
        )
    if (sm["parallel_units"] is None) != (sm["parallel_unit_label"] is None):
        errors.append(
            f"{run_id}: parallel_units and parallel_unit_label must be null together"
        )
    if (sm["value_usd"] is None) != (sm["value_kind"] is None):
        errors.append(f"{run_id}: value_usd and value_kind must be null together")
    if sm["meter_used_percent"] is not None and sm["meter_kind"] is None:
        errors.append(
            f"{run_id}: meter_used_percent requires a non-null meter_kind"
        )
    budget = sm["budget_usd"]
    if sm["cost_basis"] == "free-tier" and not (
        _is_number(budget) and budget == 0
    ):
        errors.append(f"{run_id}: free-tier requires budget_usd == 0")
    if sm["cost_basis"] == "paid-plan-price-unknown" and budget is not None:
        errors.append(
            f"{run_id}: paid-plan-price-unknown requires budget_usd null"
        )
    if sm["cost_basis"] in {"prepaid-subscription-fee", "usd-api-cap"} and not (
        _is_number(budget) and budget > 0
    ):
        errors.append(
            f"{run_id}: {sm['cost_basis']} requires budget_usd > 0"
        )

    if "budget_usd" not in run:
        errors.append(f"{run_id}: missing top-level budget_usd mirror")
    elif run["budget_usd"] != sm["budget_usd"]:
        errors.append(
            f"{run_id}: standard budget_usd {sm['budget_usd']!r} != top-level {run['budget_usd']!r}"
        )
    if "status" not in run:
        errors.append(f"{run_id}: missing top-level status mirror")
    elif run["status"] != sm["status"]:
        errors.append(
            f"{run_id}: standard status {sm['status']!r} != top-level {run['status']!r}"
        )
    if (
        isinstance(sm["status"], str)
        and sm["status"] in {"live", "announced"}
        and sm["wall_clock_hours"] is not None
    ):
        errors.append(
            f"{run_id}: {sm['status']} runs must not claim a finished wall_clock_hours"
        )

    ceiling = API_RUN_CEILING_USD
    if "legacy_over_ceiling" in run and not isinstance(
        run.get("legacy_over_ceiling"), bool
    ):
        errors.append(f"{run_id}: legacy_over_ceiling must be a boolean")
    legacy = run.get("legacy_over_ceiling") is True

    if (
        sm["cost_basis"] == "usd-api-cap"
        and _is_number(sm["budget_usd"])
        and sm["budget_usd"] > ceiling
        and not legacy
    ):
        errors.append(
            f"{run_id}: usd-api-cap budget {sm['budget_usd']} exceeds api_run_ceiling_usd {ceiling} "
            "(set legacy_over_ceiling: true only for pre-ceiling evidence)"
        )
    if legacy:
        if sm["cost_basis"] != "usd-api-cap":
            errors.append(
                f"{run_id}: legacy_over_ceiling only applies to usd-api-cap runs"
            )
        elif not _is_number(sm["budget_usd"]) or sm["budget_usd"] <= ceiling:
            errors.append(
                f"{run_id}: legacy_over_ceiling requires usd-api-cap budget above api_run_ceiling_usd {ceiling}"
            )
    return errors


def _resolve_path(base: Path, rel: str) -> Path | None:
    for candidate in (base / rel, base.parent / rel):
        if candidate.is_file():
            return candidate
    return None


def validate_manifest(
    manifest: Any,
    base: Path,
    taxonomy_path: Path,
    taxonomy: Any = None,
) -> tuple[list[str], list[Path]]:
    errors: list[str] = []
    run_paths: list[Path] = []
    if not isinstance(manifest, dict):
        return ["manifest: must be a JSON object"], run_paths
    fixture_schema = manifest.get("schema") == FIXTURE_SCHEMA
    if taxonomy is None:
        try:
            taxonomy = json.loads(Path(taxonomy_path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - taxonomy errors reported separately
            taxonomy = None

    runs = manifest.get("runs")
    if not isinstance(runs, list) or not runs:
        errors.append("manifest: runs must be a non-empty list")
    else:
        for rel in runs:
            if not _is_nonempty_str(rel):
                errors.append(f"manifest: invalid run path {rel!r}")
                continue
            resolved = _resolve_path(base, rel)
            if resolved is None:
                errors.append(f"manifest: run path does not resolve: {rel!r}")
            else:
                run_paths.append(resolved)
    run_ids: set[str] = set()
    for path in run_paths:
        try:
            run_data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - run load errors reported separately
            continue
        if isinstance(run_data, dict) and _is_nonempty_str(run_data.get("id")):
            run_ids.add(run_data["id"])

    taxonomy_rel = manifest.get("taxonomy")
    if taxonomy_rel is None:
        if not fixture_schema:
            errors.append("manifest: missing taxonomy pointer")
    elif not _is_nonempty_str(taxonomy_rel):
        errors.append("manifest: taxonomy pointer must be a non-empty path")
    else:
        resolved_taxonomy = _resolve_path(base, taxonomy_rel)
        if resolved_taxonomy is None:
            errors.append(
                f"manifest: taxonomy pointer does not resolve: {taxonomy_rel!r}"
            )
        elif Path(taxonomy_path).is_file() and (
            resolved_taxonomy.resolve() != Path(taxonomy_path).resolve()
        ):
            errors.append(
                f"manifest: taxonomy pointer {taxonomy_rel!r} resolves to "
                f"{resolved_taxonomy}, not the validated taxonomy {taxonomy_path}"
            )

    tax_qualification = (
        taxonomy.get("qualification") if isinstance(taxonomy, dict) else None
    )
    provider = manifest.get("provider")
    if provider is not None and provider != "*":
        errors.append("manifest: provider must be the wildcard '*'")
    manifest_qualification = manifest.get("qualification")
    if manifest_qualification is not None:
        if not _is_nonempty_str(manifest_qualification):
            errors.append(
                "manifest: qualification must be a non-empty string when present"
            )
        else:
            if (
                _normalize_ws(manifest_qualification)
                != CANONICAL_QUALIFICATION_RULE
            ):
                errors.append(
                    "manifest: qualification must equal the canonical rule "
                    "(platform-granted only, not gifted, borrowed, shared, or token-abused)"
                )
            if _is_nonempty_str(tax_qualification) and (
                _normalize_ws(manifest_qualification)
                != _normalize_ws(tax_qualification)
            ):
                errors.append(
                    "manifest: qualification must match taxonomy qualification"
                )
    rules = manifest.get("rules")
    if "rules" in manifest:
        if not isinstance(rules, dict):
            errors.append("manifest: rules must be an object")
        else:
            qualification = rules.get("qualification")
            if not _is_nonempty_str(qualification):
                errors.append("manifest: rules.qualification is required")
            else:
                if _normalize_ws(qualification) != CANONICAL_QUALIFICATION_RULE:
                    errors.append(
                        "manifest: rules.qualification must equal the canonical rule "
                        "(platform-granted only, not gifted, borrowed, shared, or token-abused)"
                    )
                if _is_nonempty_str(tax_qualification) and (
                    _normalize_ws(qualification)
                    != _normalize_ws(tax_qualification)
                ):
                    errors.append(
                        "manifest: rules.qualification must match taxonomy qualification"
                    )
    elif not fixture_schema:
        errors.append("manifest: missing rules.qualification")

    limits = manifest.get("limits")
    if not isinstance(limits, dict):
        errors.append("manifest: missing limits object")
    else:
        ceiling = limits.get("api_run_ceiling_usd")
        if not _is_number(ceiling) or ceiling != API_RUN_CEILING_USD:
            errors.append(
                f"manifest: limits.api_run_ceiling_usd must equal {API_RUN_CEILING_USD}"
            )
        if not _is_nonempty_str(limits.get("api_run_ceiling_basis")):
            errors.append(
                "manifest: limits.api_run_ceiling_basis text is required"
            )

    for field in ("featured_run_id", "live_strip_run_id"):
        if field not in manifest:
            if not fixture_schema:
                errors.append(f"manifest: missing {field}")
            continue
        value = manifest.get(field)
        if not _is_nonempty_str(value):
            errors.append(f"manifest: {field} must be a non-empty run id")
        elif value not in run_ids:
            errors.append(
                f"manifest: {field} {value!r} does not match any run id in manifest runs"
            )
    return errors, run_paths


def validate_dataset(
    base: Path, taxonomy_path: Path
) -> tuple[list[str], dict]:
    base = Path(base)
    taxonomy_path = Path(taxonomy_path)
    errors: list[str] = []
    taxonomy: Any = None
    manifest: Any = None

    try:
        taxonomy = json.loads(taxonomy_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - report as validation error
        errors.append(f"taxonomy: cannot load {taxonomy_path}: {exc}")
    try:
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - report as validation error
        errors.append(f"manifest: cannot load {base / 'manifest.json'}: {exc}")

    if taxonomy is None or manifest is None:
        summary = {
            "runs": 0,
            "categories": 0,
            "variants": 0,
            "errors": len(errors),
        }
        return errors, summary

    errors.extend(validate_taxonomy(taxonomy))
    manifest_errors, run_paths = validate_manifest(
        manifest, base, taxonomy_path, taxonomy
    )
    errors.extend(manifest_errors)
    limits = manifest.get("limits") if isinstance(manifest, dict) else {}
    if not isinstance(limits, dict):
        limits = {}

    runs: list[dict] = []
    seen_ids: set[str] = set()
    covered: Counter[tuple[str, str]] = Counter()
    category_covered: Counter[str] = Counter()
    for path in run_paths:
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - report as validation error
            errors.append(f"run: cannot load {path}: {exc}")
            continue
        if not isinstance(run, dict):
            errors.append(f"run: {path} must contain a JSON object")
            continue
        runs.append(run)
        run_id = run.get("id")
        if not _is_nonempty_str(run_id):
            errors.append(f"{path.name}: missing string run id")
        elif run_id in seen_ids:
            errors.append(f"dataset: duplicate run id {run_id!r}")
        else:
            seen_ids.add(run_id)
        errors.extend(validate_run(run, taxonomy, limits))
        cat = run.get("category")
        variant = run.get("category_variant")
        if isinstance(cat, str):
            category_covered[cat] += 1
        if isinstance(cat, str) and isinstance(variant, str):
            covered[(cat, variant)] += 1

    if isinstance(taxonomy, dict) and isinstance(taxonomy.get("categories"), dict):
        for cat, meta in taxonomy["categories"].items():
            if not isinstance(meta, dict):
                continue
            cat_status = meta.get("status")
            cat_count = category_covered.get(cat, 0)
            if cat_status in {"proposed", "deprecated"} and cat_count > 0:
                errors.append(
                    f"dataset: {cat_status} category {cat} has {cat_count} run(s)"
                )
            variants = meta.get("variants")
            if not isinstance(variants, dict):
                variants = {}
            if cat_status == "active":
                active_variants = [
                    v
                    for v, vmeta in variants.items()
                    if isinstance(vmeta, dict) and vmeta.get("status") == "active"
                ]
                if not active_variants:
                    errors.append(
                        f"dataset: active category {cat} needs at least one active variant"
                    )
            for variant, vmeta in variants.items():
                if not isinstance(vmeta, dict):
                    continue
                count = covered.get((cat, variant), 0)
                status = vmeta.get("status")
                if status == "active" and count < 1:
                    errors.append(
                        f"dataset: active variant {cat}/{variant} has no run"
                    )
                elif status in {"proposed", "deprecated"} and count > 0:
                    errors.append(
                        f"dataset: {status} variant {cat}/{variant} has {count} run(s)"
                    )

    errors.extend(provider_vocabulary_errors(taxonomy, runs))

    categories = taxonomy.get("categories", {}) if isinstance(taxonomy, dict) else {}
    variants = sum(
        len(meta.get("variants", {}))
        for meta in categories.values()
        if isinstance(meta, dict) and isinstance(meta.get("variants"), dict)
    )
    statuses = Counter(
        run.get("status") for run in runs if isinstance(run.get("status"), str)
    )
    budgets = {"null": 0, "zero": 0, "positive": 0}
    for run in runs:
        sm = run.get("standard_metrics")
        budget = sm.get("budget_usd") if isinstance(sm, dict) else run.get("budget_usd")
        if budget is None:
            budgets["null"] += 1
        elif _is_number(budget) and budget == 0:
            budgets["zero"] += 1
        else:
            budgets["positive"] += 1
    summary = {
        "runs": len(runs),
        "categories": len(categories) if isinstance(categories, dict) else 0,
        "variants": variants,
        "variants_covered": sum(1 for count in covered.values() if count > 0),
        "statuses": dict(sorted(statuses.items())),
        "budgets": budgets,
        "errors": len(errors),
    }
    return errors, summary


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Validate a Token Speedrun dataset against the metrics contract."
    )
    parser.add_argument(
        "--base",
        default=str(repo_root / "speedrun" / "data"),
        help="directory containing manifest.json",
    )
    parser.add_argument(
        "--taxonomy",
        default=str(repo_root / "speedrun" / "data" / "categories.json"),
        help="path to categories.json taxonomy",
    )
    args = parser.parse_args(argv)
    try:
        errors, summary = validate_dataset(Path(args.base), Path(args.taxonomy))
    except Exception as exc:  # noqa: BLE001 - top-level CLI error
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps({"ok": not errors, "summary": summary, "errors": errors}, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
