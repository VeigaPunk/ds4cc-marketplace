"""Contract tests for speedrun/style.css: tokens, fallbacks, responsive, a11y, print."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STYLE_CSS = ROOT / "speedrun" / "style.css"


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def parse_declarations(text: str) -> list[tuple[str, str]]:
    declarations: list[tuple[str, str]] = []
    for part in text.split(";"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        prop, value = part.split(":", 1)
        declarations.append((prop.strip(), normalize_ws(value)))
    return declarations


class Rule:
    __slots__ = ("context", "selector", "declarations", "order")

    def __init__(self, context, selector, declarations, order):
        self.context = tuple(context)
        self.selector = normalize_ws(selector)
        self.declarations = declarations
        self.order = order

    def selectors(self) -> list[str]:
        return [part.strip() for part in self.selector.split(",") if part.strip()]

    def values(self, prop: str) -> list[str]:
        return [value for name, value in self.declarations if name == prop]

    def value(self, prop: str) -> str | None:
        found = self.values(prop)
        return found[-1] if found else None

    def in_context(self, needle: str) -> bool:
        return any(needle in ctx for ctx in self.context)


def parse_css(css: str):
    css = strip_comments(css)
    rules: list[Rule] = []
    at_rules: list[tuple[tuple[str, ...], str]] = []
    counter = [0]

    def skip_block(index: int) -> int:
        depth = 1
        while index < len(css) and depth:
            if css[index] == "{":
                depth += 1
            elif css[index] == "}":
                depth -= 1
            index += 1
        return index

    def parse_region(index: int, context: list[str]) -> int:
        buffer: list[str] = []
        while index < len(css):
            ch = css[index]
            if ch == "}":
                return index + 1
            if ch == "{":
                prelude = normalize_ws("".join(buffer))
                buffer = []
                if prelude.startswith("@"):
                    at_rules.append((tuple(context), prelude))
                    if prelude.startswith("@font-face") or prelude.startswith("@page"):
                        index = skip_block(index + 1)
                    else:
                        index = parse_region(index + 1, context + [prelude])
                else:
                    end = css.find("}", index)
                    if end == -1:
                        raise AssertionError(f"Unclosed rule: {prelude}")
                    declarations = parse_declarations(css[index + 1 : end])
                    rules.append(Rule(context, prelude, declarations, counter[0]))
                    counter[0] += 1
                    index = end + 1
            elif ch == ";":
                statement = normalize_ws("".join(buffer))
                buffer = []
                if statement:
                    at_rules.append((tuple(context), statement))
                index += 1
            else:
                buffer.append(ch)
                index += 1
        return index

    parse_region(0, [])
    return rules, at_rules


CSS_TEXT = STYLE_CSS.read_text(encoding="utf-8")
CSS_CLEAN = strip_comments(CSS_TEXT)
RULES, AT_RULES = parse_css(CSS_TEXT)


def find_rules(selector=None, context=None, contains=None):
    found = []
    for rule in RULES:
        if context is not None and not rule.in_context(context):
            continue
        if selector is not None and selector not in rule.selectors():
            continue
        if contains is not None and contains not in rule.selector:
            continue
        found.append(rule)
    return found


def prop_values(selector: str, prop: str, context=None, contains=None) -> list[str]:
    values: list[str] = []
    for rule in find_rules(selector=selector, context=context, contains=contains):
        values.extend(rule.values(prop))
    return values


def base_root_props() -> dict[str, str]:
    props: dict[str, str] = {}
    for rule in RULES:
        if rule.context:
            continue
        if ":root" in rule.selectors():
            for prop, value in rule.declarations:
                if prop.startswith("--"):
                    props[prop] = value
    return props


def print_root_props() -> dict[str, str]:
    props: dict[str, str] = {}
    for rule in find_rules(context="@media print"):
        if ":root" in rule.selectors():
            for prop, value in rule.declarations:
                if prop.startswith("--"):
                    props[prop] = value
    return props


def parse_hex(value: str):
    match = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", value.strip())
    if not match:
        return None
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return tuple(int(digits[i : i + 2], 16) for i in (0, 2, 4))


def relative_luminance(rgb) -> float:
    def channel(value: int) -> float:
        c = value / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    fg = parse_hex(fg_hex)
    bg = parse_hex(bg_hex)
    if fg is None or bg is None:
        raise AssertionError(f"Expected hex colors, got {fg_hex!r} and {bg_hex!r}")
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def rem_value(value: str) -> float:
    match = re.search(r"(-?\d+(?:\.\d+)?)rem", value)
    if not match:
        raise AssertionError(f"Expected rem value, got {value!r}")
    return float(match.group(1))


def px_value(value: str) -> float:
    match = re.search(r"(-?\d+(?:\.\d+)?)(px|rem)", value)
    if not match:
        raise AssertionError(f"Expected px/rem length, got {value!r}")
    number = float(match.group(1))
    return number * 16.0 if match.group(2) == "rem" else number


class StyleSheetStructureTests(unittest.TestCase):
    def test_braces_balanced_and_expected_rules_parse(self):
        depth = 0
        for ch in CSS_CLEAN:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                self.assertGreaterEqual(depth, 0, "stray closing brace")
        self.assertEqual(depth, 0, "unbalanced braces in style.css")
        self.assertGreater(len(RULES), 80)
        self.assertTrue(any(":root" in r.selectors() for r in RULES))

    def test_no_external_assets_imports_or_provider_names(self):
        self.assertNotRegex(CSS_CLEAN, r"@import\b")
        self.assertNotRegex(CSS_CLEAN, r"https?://")
        self.assertNotRegex(CSS_CLEAN, r"url\(\s*['\"]?//")
        for url in re.findall(r"url\(\s*['\"]?([^'\")]+)", CSS_CLEAN):
            self.assertTrue(
                url.startswith("assets/fonts/"),
                f"unexpected external/non-font asset url: {url}",
            )
        provider_pattern = re.compile(
            r"\b(moonshot|kimi|openai|codex|cursor(?!\s*:)|anysphere|xai|grok|devin|alibaba|claude|gemini|anthropic)\b",
            re.I,
        )
        self.assertIsNone(provider_pattern.search(CSS_CLEAN))

    def test_existing_and_new_selectors_present(self):
        required = [
            ".top",
            ".nav",
            ".skip-link",
            ".panel",
            ".panel.live",
            ".info-tip",
            ".receipt img",
            ".metrics",
            ".board-wrap",
            ".board",
            ".filter-chip",
            ".taxonomy-category",
            ".taxonomy-badge[data-status]",
            ".taxonomy-meta",
            ".report-dataset",
            ".report-card",
            ".report-block",
            ".coverage-row",
            ".coverage-bar",
            ".coverage-fill",
            ".comparability-item",
            ".rubric-total",
            ".rubric-axis",
            ".rubric-bar",
            ".rubric-fill",
            ".rules",
            ".foot",
            ".chips",
            ".chip",
            ".last-msg",
            ".repo-btn",
            ".curve-fill",
            ".meter-fill",
            ".visually-hidden",
            ".board-wrap:focus-visible",
            ".report-glossary",
            ".glossary-row",
            ".comparability-rule",
            ".comparability-variants",
            ".board-qual",
            ".run-source",
            ".board-archive-notice",
            ".data-warning",
            ".panel-error",
            ".rubric-trail",
            ".rubric-trail-entry",
            ".rubric-trail-warning",
            ".rubric-score-out-of",
        ]
        all_selectors = set()
        for rule in RULES:
            all_selectors.update(rule.selectors())
        missing = [sel for sel in required if sel not in all_selectors]
        self.assertEqual(missing, [], f"missing selectors: {missing}")

    def test_hidden_attribute_utility(self):
        rule = find_rules(selector="[hidden]")
        self.assertTrue(rule)
        self.assertEqual(rule[-1].value("display"), "none !important")


class TokenAndFallbackTests(unittest.TestCase):
    def test_faint_passes_wcag_aa_on_panel_and_surfaces(self):
        props = base_root_props()
        faint = props["--faint"]
        for bg_name in ("--panel", "--surface-2", "--bg-deep", "--bg"):
            ratio = contrast_ratio(faint, props[bg_name])
            self.assertGreaterEqual(
                ratio,
                4.5,
                f"--faint {faint} on {bg_name} {props[bg_name]} is {ratio:.2f}:1 (< 4.5:1)",
            )
        self.assertNotEqual(faint.lower(), "#6d838c")

    def test_print_theme_tokens_are_light_and_accessible(self):
        props = print_root_props()
        expected = {
            "--bg": "#fff",
            "--bg-deep": "#fff",
            "--panel": "#fff",
            "--text": "#111",
            "--muted": "#333",
            "--faint": "#555",
            "--line": "#bbb",
            "--leaf": "#1f6b4a",
            "--teal": "#2f6f6a",
        }
        for name, value in expected.items():
            self.assertEqual(props.get(name, "").lower(), value, f"print {name}")
        for name in ("--text", "--muted", "--faint", "--leaf", "--teal", "--warn", "--bad"):
            ratio = contrast_ratio(props[name], props["--bg"])
            self.assertGreaterEqual(ratio, 4.5, f"print {name} contrast {ratio:.2f}:1 on white")

    def test_line_token_has_fallback_then_supports_color_mix(self):
        base_props = base_root_props()
        self.assertRegex(
            base_props["--line"],
            r"^rgba\(\s*232,\s*240,\s*242,\s*0\.12\s*\)$",
        )
        supports = [
            prelude
            for _, prelude in AT_RULES
            if prelude.startswith("@supports") and "color-mix" in prelude
        ]
        self.assertTrue(
            any("color-mix(in oklab, #e8f0f2 12%, transparent)" in s for s in supports),
            f"missing @supports guard, got {supports}",
        )
        supports_line = [
            rule.value("--line")
            for rule in find_rules(context="@supports")
            if ":root" in rule.selectors()
        ]
        self.assertTrue(
            any(v and "color-mix(in oklab, #e8f0f2 12%, transparent)" in v for v in supports_line),
            f"@supports :root --line missing: {supports_line}",
        )

    def test_every_direct_color_mix_use_has_plain_fallback_declaration(self):
        checked = []
        for rule in RULES:
            if any(ctx.startswith("@supports") for ctx in rule.context):
                continue
            plain_props: set[str] = set()
            for prop, value in rule.declarations:
                if "color-mix(" in value:
                    self.assertIn(
                        prop,
                        plain_props,
                        f"{rule.selector} uses color-mix for {prop} without a prior fallback",
                    )
                    checked.append((rule.selector, prop))
                else:
                    plain_props.add(prop)
        selectors = {sel for sel, _ in checked}
        for expected in (
            ".top",
            ".panel.live",
            ".curve-fill",
            ".last-msg",
            '.taxonomy-badge[data-status="proposed"]',
            '.taxonomy-badge[data-status="deprecated"]',
        ):
            self.assertIn(expected, selectors, f"expected color-mix fallback coverage for {expected}")
        self.assertGreaterEqual(len(checked), 6)


class LayoutAccessibilityTests(unittest.TestCase):
    def test_anchor_scroll_offsets_desktop_and_mobile(self):
        html_rule = find_rules(selector="html")
        base_html = [r for r in html_rule if not r.context]
        self.assertTrue(any(r.value("scroll-padding-top") == "10.5rem" for r in base_html))
        for target in ("section[id]", "#main"):
            values = [r.value("scroll-margin-top") for r in find_rules(selector=target) if not r.context]
            self.assertIn("10.5rem", values, f"desktop scroll-margin-top for {target}")

        top_base = [r for r in find_rules(selector=".top") if not r.context]
        self.assertTrue(any(r.value("position") == "sticky" for r in top_base))

        mobile_context = "@media (max-width: 720px)"
        top_mobile = find_rules(selector=".top", context=mobile_context)
        self.assertTrue(any(r.value("position") == "static" for r in top_mobile))
        mobile_html = find_rules(selector="html", context=mobile_context)
        self.assertTrue(any(r.value("scroll-padding-top") == "1rem" for r in mobile_html))
        for target in ("section[id]", "#main"):
            values = [r.value("scroll-margin-top") for r in find_rules(selector=target, context=mobile_context)]
            self.assertIn("1rem", values, f"mobile scroll-margin-top for {target}")

        main_focus = find_rules(selector="#main:focus")
        self.assertTrue(any(r.value("outline") == "none" for r in main_focus))

    def test_receipt_image_reserves_aspect_ratio(self):
        values = prop_values(".receipt img", "aspect-ratio")
        self.assertTrue(any(re.fullmatch(r"1076\s*/\s*589", v) for v in values), values)
        self.assertIn("auto", prop_values(".receipt img", "height"))

    def test_focus_styles_and_reduced_motion(self):
        for rule in find_rules(selector=".info-tip:focus-visible"):
            self.assertNotEqual(
                rule.value("outline"),
                "none",
                "info-tip focus-visible must not remove the global outline",
            )
        global_focus = find_rules(selector="a:focus-visible")
        self.assertTrue(global_focus)
        focus_rule = global_focus[-1]
        self.assertTrue(
            {"a:focus-visible", "button:focus-visible", "[tabindex]:focus-visible"}.issubset(
                set(focus_rule.selectors())
            )
        )
        self.assertEqual(focus_rule.value("outline"), "2px solid var(--focus)")
        self.assertEqual(focus_rule.value("outline-offset"), "2px")
        wrap_focus = find_rules(selector=".board-wrap:focus-visible")
        self.assertTrue(wrap_focus)
        self.assertEqual(wrap_focus[-1].value("outline"), "2px solid var(--focus)")
        self.assertEqual(wrap_focus[-1].value("outline-offset"), "2px")

        reduced = find_rules(context="prefers-reduced-motion: reduce")
        self.assertTrue(any(r.value("scroll-behavior") == "auto" for r in reduced))
        tooltip_reduced = [
            r
            for r in reduced
            if ".info-tip [role=\"tooltip\"]" in r.selectors()
        ]
        self.assertTrue(tooltip_reduced, "reduced motion must disable tooltip transition")
        self.assertEqual(tooltip_reduced[-1].value("transition"), "none")

        base_tooltip = [
            r
            for r in find_rules(selector='.info-tip [role="tooltip"]')
            if not r.context
        ]
        self.assertTrue(base_tooltip)
        self.assertGreater(
            tooltip_reduced[-1].order,
            base_tooltip[-1].order,
            "reduced-motion tooltip override must come after the base transition rule",
        )

    def test_progress_bar_contrast_and_visible_tracks(self):
        coverage_fill = find_rules(selector=".coverage-fill")
        backgrounds = [r.value("background") for r in coverage_fill if r.value("background")]
        self.assertTrue(backgrounds)
        gradient = backgrounds[-1]
        self.assertIn("var(--teal)", gradient)
        self.assertNotIn("var(--leaf-dim)", gradient)
        self.assertRegex(gradient, r"linear-gradient\(\s*90deg,\s*var\(--teal\)")

        coverage_bar = [r for r in find_rules(selector=".coverage-bar") if not r.context]
        self.assertTrue(coverage_bar)
        self.assertRegex(coverage_bar[-1].value("border") or "", r"1px solid var\(--line\)")
        rubric_fill = [r for r in find_rules(selector=".rubric-fill") if not r.context]
        self.assertTrue(rubric_fill)
        rubric_gradient = rubric_fill[-1].value("background") or ""
        self.assertIn("var(--teal)", rubric_gradient)
        self.assertIn("var(--leaf)", rubric_gradient)

        props = base_root_props()
        for token in ("--teal", "--leaf"):
            for surface in ("--surface-2", "--panel"):
                ratio = contrast_ratio(props[token], props[surface])
                self.assertGreaterEqual(
                    ratio,
                    3.0,
                    f"{token} on {surface} is {ratio:.2f}:1 (< 3:1 non-text contrast)",
                )

    def test_badges_and_labels_are_readable(self):
        badge = find_rules(selector=".taxonomy-badge[data-status]")
        self.assertTrue(badge)
        self.assertGreaterEqual(rem_value(badge[-1].value("font-size")), 0.75)

        for status in ("proposed", "deprecated"):
            rule = find_rules(selector=f'.taxonomy-badge[data-status="{status}"]')
            self.assertTrue(rule)
            mix_values = [v for v in rule[-1].values("border-color") if "color-mix(" in v]
            self.assertTrue(mix_values, f"{status} badge border must use color-mix")
            percent = int(re.search(r"(\d+)%", mix_values[-1]).group(1))
            self.assertGreaterEqual(percent, 60, f"{status} badge border mix {percent}% < 60%")

        for selector in (".report-subhead", ".report-card-label", ".filter-label"):
            rules = find_rules(selector=selector)
            self.assertTrue(rules, selector)
            size = rules[-1].value("font-size")
            self.assertIsNotNone(size, selector)
            self.assertGreaterEqual(rem_value(size), 0.75, selector)

        hidden = find_rules(selector=".visually-hidden")
        self.assertTrue(hidden)
        rule = hidden[-1]
        self.assertTrue((rule.value("position") or "").startswith("absolute"))
        self.assertTrue((rule.value("width") or "").startswith("1px"))
        self.assertTrue((rule.value("height") or "").startswith("1px"))
        self.assertTrue((rule.value("overflow") or "").startswith("hidden"))
        self.assertIn("nowrap", rule.value("white-space") or "")
        self.assertIsNotNone(rule.value("clip"))

    def test_board_fits_desktop_and_stacks_as_cards_on_mobile(self):
        board_base = [r for r in find_rules(selector=".board") if not r.context]
        self.assertTrue(board_base)
        self.assertEqual(board_base[-1].value("min-width"), "0")
        self.assertNotRegex(CSS_CLEAN, r"min-width:\s*980px")
        size = rem_value(board_base[-1].value("font-size"))
        self.assertGreaterEqual(size, 0.7)
        self.assertLessEqual(size, 0.8)

        width_rules = {}
        for rule in find_rules(context="@media screen and (min-width: 721px)"):
            for selector in rule.selectors():
                match = re.search(r"\.board (?:th|td):nth-child\((\d+)\)", selector)
                if match:
                    width = rule.value("width")
                    if width and width.endswith("%"):
                        width_rules[int(match.group(1))] = float(width[:-1])
        self.assertEqual(sorted(width_rules), list(range(1, 12)))
        self.assertAlmostEqual(sum(width_rules.values()), 100.0, places=3)

        mobile = "@media (max-width: 720px)"
        self.assertTrue(
            any(r.value("display") == "block" for r in find_rules(selector=".board", context=mobile))
        )
        thead_mobile = find_rules(selector=".board thead", context=mobile)
        self.assertTrue(thead_mobile)
        thead_rule = thead_mobile[-1]
        hidden_visually = (
            (thead_rule.value("position") or "") == "absolute"
            or "hidden" in (thead_rule.value("overflow") or "")
            or (thead_rule.value("display") or "") == "none"
        )
        self.assertTrue(hidden_visually, "mobile thead must be hidden visually")
        self.assertNotEqual(thead_rule.value("display"), "table-header-group")

        tr_mobile = find_rules(selector=".board tr", context=mobile)
        self.assertTrue(any(r.value("display") == "block" for r in tr_mobile))
        td_mobile = find_rules(selector=".board td", context=mobile)
        self.assertTrue(any(r.value("display") == "block" for r in td_mobile))
        before_mobile = find_rules(selector=".board td[data-label]::before", context=mobile)
        self.assertTrue(before_mobile)
        self.assertEqual(before_mobile[-1].value("content"), "attr(data-label)")

    def test_main_centered_and_mobile_nav_chips_ergonomics(self):
        main_rules = [r for r in find_rules(selector="main") if not r.context]
        self.assertTrue(any(r.value("margin-inline") == "auto" for r in main_rules))

        mobile = "@media (max-width: 720px)"
        nav_rules = find_rules(selector=".nav", context=mobile)
        self.assertTrue(nav_rules)
        self.assertEqual(nav_rules[-1].value("flex-wrap"), "nowrap")
        self.assertEqual(nav_rules[-1].value("overflow-x"), "auto")
        self.assertEqual(nav_rules[-1].value("min-width"), "0")
        nav_links = find_rules(selector=".nav a", context=mobile)
        self.assertTrue(nav_links)
        self.assertGreaterEqual(px_value(nav_links[-1].value("min-height")), 36)

        chips = find_rules(selector=".filter-chips", context=mobile)
        self.assertTrue(chips)
        self.assertEqual(chips[-1].value("flex-wrap"), "nowrap")
        self.assertEqual(chips[-1].value("overflow-x"), "auto")
        self.assertEqual(chips[-1].value("max-width"), "100%")
        chip = find_rules(selector=".filter-chip", context=mobile)
        self.assertTrue(chip)
        self.assertGreaterEqual(px_value(chip[-1].value("min-height")), 36)


class PrintStylesheetTests(unittest.TestCase):
    def test_print_media_uses_light_theme_and_compact_layout(self):
        print_rules = find_rules(context="@media print")
        self.assertTrue(print_rules, "missing @media print block")
        self.assertRegex(CSS_CLEAN, r"@page\s*\{[^}]*margin\s*:\s*12mm")
        self.assertRegex(CSS_CLEAN, r"@page\s*\{[^}]*size\s*:\s*landscape")

        top = find_rules(selector=".top", context="@media print")
        self.assertTrue(any(r.value("position") == "static" for r in top))
        for selector in (".nav", ".skip-link", ".filter-group", ".filter-chips", ".info-tip"):
            rules = find_rules(selector=selector, context="@media print")
            self.assertTrue(rules, f"print should hide {selector}")
            self.assertTrue(
                any("none" in (r.value("display") or "") for r in rules),
                f"print {selector} should be display none",
            )

        wrap = find_rules(selector=".board-wrap", context="@media print")
        self.assertTrue(wrap)
        self.assertTrue(
            any(
                r.value("overflow") == "visible" or r.value("overflow-x") == "visible"
                for r in wrap
            )
        )
        board = find_rules(selector=".board", context="@media print")
        self.assertTrue(board)
        board_rule = board[-1]
        self.assertEqual(board_rule.value("display"), "table")
        self.assertEqual(board_rule.value("min-width"), "0")
        self.assertEqual(board_rule.value("width"), "100%")
        self.assertEqual(board_rule.value("font-size"), "8pt")

        thead = find_rules(selector=".board thead", context="@media print")
        self.assertTrue(any(r.value("display") == "table-header-group" for r in thead))
        self.assertTrue(any(r.value("display") == "table-row-group" for r in find_rules(selector=".board tbody", context="@media print")))
        self.assertTrue(any(r.value("display") == "table-row" for r in find_rules(selector=".board tr", context="@media print")))
        self.assertTrue(any(r.value("display") == "table-cell" for r in find_rules(selector=".board td", context="@media print")))
        before = find_rules(selector=".board td[data-label]::before", context="@media print")
        self.assertTrue(before)
        self.assertTrue(
            before[-1].value("content") == "none" or before[-1].value("display") == "none",
            "print must disable mobile card labels",
        )

        links = find_rules(selector="a", context="@media print")
        self.assertTrue(any(r.value("color") == "inherit" for r in links))
        self.assertTrue(any(r.value("text-decoration") == "none" for r in links))

    def test_print_pagination_and_bar_color_preservation(self):
        print_rules = find_rules(context="@media print")
        avoid_selectors = {
            "tr",
            ".report-card",
            ".report-block",
            ".rubric-axis",
            ".taxonomy-category",
            ".comparability-item",
            ".coverage-row",
            ".rubric-trail-entry",
            ".glossary-row",
        }
        covered = set()
        for rule in print_rules:
            if rule.value("break-inside") == "avoid":
                covered.update(rule.selectors())
        self.assertTrue(
            avoid_selectors.issubset(covered),
            f"missing break-inside avoid for: {sorted(avoid_selectors - covered)}",
        )

        heading_break = [
            r
            for r in print_rules
            if r.value("break-after") == "avoid"
            and {"h2", "h3"}.issubset(set(r.selectors()))
        ]
        self.assertTrue(heading_break, "h2/h3 must use break-after: avoid in print")

        bar_rule = [
            r
            for r in print_rules
            if ".coverage-fill" in r.selectors() and ".rubric-fill" in r.selectors()
        ]
        self.assertTrue(bar_rule, "print bar print-color-adjust rule missing")
        self.assertTrue(any(r.value("print-color-adjust") == "exact" for r in bar_rule))
        self.assertTrue(any(r.value("-webkit-print-color-adjust") == "exact" for r in bar_rule))

    def test_print_comes_after_mobile_and_resets_card_layout(self):
        mobile = "@media (max-width: 720px)"
        mobile_board = [
            r for r in find_rules(selector=".board", context=mobile) if r.value("display") == "block"
        ]
        print_board = [
            r for r in find_rules(selector=".board", context="@media print") if r.value("display") == "table"
        ]
        self.assertTrue(mobile_board)
        self.assertTrue(print_board)
        self.assertGreater(
            print_board[-1].order,
            mobile_board[-1].order,
            "print rules must override the mobile card layout",
        )


if __name__ == "__main__":
    unittest.main()
