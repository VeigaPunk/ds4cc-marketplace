"""Contract tests for the speedrun board filters, lifecycle, resilience and page copy.

Covers CONTRACT.md C3:
- pure Node checks for board.js (4-key filters/hash, matchRun, qualification, safeHref)
- static index.html / main.js contract checks
- optional local HTTP + headless Chromium smoke checks for DOM/degraded paths
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEEDRUN = ROOT / "speedrun"
INDEX_HTML = SPEEDRUN / "index.html"
MAIN_JS = SPEEDRUN / "main.js"
BOARD_JS = SPEEDRUN / "board.js"
DATA = SPEEDRUN / "data"
MANIFEST_PATH = DATA / "manifest.json"
TAXONOMY_PATH = DATA / "categories.json"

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


def find_node() -> str | None:
    candidates = [
        shutil.which("node"),
        str(Path.home() / ".local/share/fnm/aliases/default/bin/node"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def find_chromium() -> str | None:
    for name in (
        "chromium",
        "chromium-browser",
        "google-chrome",
        "google-chrome-stable",
    ):
        candidate = shutil.which(name)
        if candidate:
            return candidate
    return None


NODE = find_node()
CHROMIUM = find_chromium()


NODE_HARNESS = r"""
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const board = await import(pathToFileURL(process.env.BOARD_JS).href);
for (const name of [
  "boardFilters",
  "matchRun",
  "parseBoardHash",
  "serializeBoardHash",
  "qualificationOf",
  "isLegacyEvidenceRun",
  "safeHref",
]) {
  assert.equal(typeof board[name], "function", `board.js must export ${name}`);
}

const taxonomy = {
  schema: "speedrun.categories/1",
  categories: {
    fleet: {
      label: "Fleet",
      order: 30,
      status: "active",
      aliases: ["fleets"],
      variants: {
        "budget-fleet": {
          label: "Budget fleet",
          order: 20,
          status: "active",
          aliases: [],
        },
        "quota-fleet": {
          label: "Quota fleet",
          order: 10,
          status: "active",
          aliases: ["quota"],
        },
        "empty-fleet": {
          label: "Empty fleet",
          order: 30,
          status: "active",
          aliases: [],
        },
        "retired-fleet": {
          label: "Retired fleet",
          order: 40,
          status: "deprecated",
          aliases: ["old-fleet"],
          deprecated_at: "2026-12-16",
          deprecation_reason: "Retired variant.",
        },
      },
    },
    oneshot: {
      label: "Oneshot",
      order: 20,
      status: "active",
      aliases: [],
      variants: {
        "burst-swarm": {
          label: "Burst swarm",
          order: 10,
          status: "active",
          aliases: [],
        },
      },
    },
    retired: {
      label: "Retired",
      order: 90,
      status: "deprecated",
      aliases: ["old"],
      variants: {
        "old-variant": {
          label: "Old variant",
          order: 10,
          status: "active",
          aliases: [],
        },
      },
    },
    upcoming: {
      label: "Upcoming",
      order: 95,
      status: "proposed",
      aliases: [],
      variants: {
        planned: {
          label: "Planned",
          order: 10,
          status: "proposed",
          aliases: [],
        },
      },
    },
  },
};

function makeRun(id, status, category, variant, sm = {}, top = {}) {
  return {
    id,
    status,
    category,
    category_variant: variant,
    standard_metrics: {
      subscription_granted: false,
      subscription_grant_source: "self-paid",
      status,
      ...sm,
    },
    ...top,
  };
}

const platformGranted = makeRun(
  "platform",
  "closed",
  "fleet",
  "quota-fleet",
  { subscription_granted: true, subscription_grant_source: "platform" }
);
const legacyClosed = makeRun("legacy", "closed", "fleet", "quota-fleet");
const legacyLive = makeRun("live", "live", "fleet", "budget-fleet", {
  subscription_grant_source: "none",
});
const announced = makeRun("announced", "announced", "oneshot", "burst-swarm");
const runs = [platformGranted, legacyClosed, legacyLive, announced];

assert.equal(board.qualificationOf(platformGranted), "platform-granted");
assert.equal(board.qualificationOf(legacyClosed), "legacy-pre-grant");
assert.equal(board.qualificationOf(legacyLive), "legacy-pre-grant");
assert.equal(board.qualificationOf({}), "legacy-pre-grant");
assert.equal(
  board.qualificationOf({
    subscription_granted: true,
    subscription_grant_source: "platform",
  }),
  "platform-granted"
);
assert.equal(board.isLegacyEvidenceRun(legacyClosed), true);
assert.equal(board.isLegacyEvidenceRun(platformGranted), false);
assert.equal(
  board.isLegacyEvidenceRun({
    standard_metrics: {
      subscription_granted: true,
      subscription_grant_source: "platform",
    },
    legacy_pre_grant_rule: true,
  }),
  true
);
assert.equal(board.isLegacyEvidenceRun({}), false);

const filters = board.boardFilters(taxonomy, runs);
assert.deepEqual(filters.categories, [
  { slug: "oneshot", label: "Oneshot", count: 1 },
  { slug: "fleet", label: "Fleet", count: 3 },
]);
assert.deepEqual(
  filters.variants.map((v) => [v.category, v.slug, v.count]),
  [
    ["oneshot", "burst-swarm", 1],
    ["fleet", "quota-fleet", 2],
    ["fleet", "budget-fleet", 1],
    ["fleet", "empty-fleet", 0],
  ]
);
assert.deepEqual(filters.statuses, [
  { slug: "closed", label: "Closed", count: 2 },
  { slug: "live", label: "Live", count: 1 },
  { slug: "announced", label: "Announced", count: 1 },
]);
assert.deepEqual(filters.qualifications, [
  { slug: "platform-granted", label: "Platform-granted", count: 1 },
  { slug: "legacy-pre-grant", label: "Legacy pre-grant", count: 3 },
]);
// Empty run list still yields all fixed chips (including zero-count ones).
const emptyFilters = board.boardFilters(taxonomy, []);
assert.deepEqual(
  emptyFilters.statuses.map((s) => [s.slug, s.count]),
  [
    ["closed", 0],
    ["live", 0],
    ["announced", 0],
  ]
);
assert.deepEqual(
  emptyFilters.qualifications.map((q) => [q.slug, q.count]),
  [
    ["platform-granted", 0],
    ["legacy-pre-grant", 0],
  ]
);

assert.equal(board.matchRun(legacyClosed, {}), true);
assert.equal(board.matchRun(legacyClosed, { status: "closed" }), true);
assert.equal(board.matchRun(legacyClosed, { status: "live" }), false);
assert.equal(
  board.matchRun(legacyClosed, { qualification: "legacy-pre-grant" }),
  true
);
assert.equal(
  board.matchRun(legacyClosed, { qualification: "platform-granted" }),
  false
);
assert.equal(
  board.matchRun(platformGranted, { qualification: "platform-granted" }),
  true
);
assert.equal(
  board.matchRun(
    { ...legacyClosed, qualification: "platform-granted" },
    { qualification: "platform-granted" }
  ),
  true,
  "explicit run.qualification must be preferred over qualificationOf"
);
assert.equal(
  board.matchRun(legacyClosed, {
    category: "fleet",
    variant: "quota-fleet",
    status: "closed",
    qualification: "legacy-pre-grant",
  }),
  true
);
assert.equal(
  board.matchRun(legacyClosed, {
    category: "fleet",
    variant: "quota-fleet",
    status: "closed",
    qualification: "platform-granted",
  }),
  false
);

const emptyHash = { category: "", variant: "", status: "", qualification: "" };
assert.deepEqual(board.parseBoardHash("#board", taxonomy), emptyHash);
assert.deepEqual(board.parseBoardHash("#thesis", taxonomy), emptyHash);
assert.deepEqual(board.parseBoardHash("", taxonomy), emptyHash);
assert.deepEqual(
  board.parseBoardHash(
    "#board?category=fleets&variant=quota&status=live&qualification=platform-granted",
    taxonomy
  ),
  {
    category: "fleet",
    variant: "quota-fleet",
    status: "live",
    qualification: "platform-granted",
  }
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?category=fleet&variant=quota-fleet&status=bogus&qualification=gifted",
    taxonomy
  ),
  { category: "fleet", variant: "quota-fleet", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash("#board?category=old&variant=old-variant", taxonomy),
  emptyHash
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?category=fleet&variant=retired-fleet&status=closed",
    taxonomy
  ),
  { category: "fleet", variant: "", status: "closed", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash("#board?variant=quota", taxonomy),
  { category: "", variant: "quota-fleet", status: "", qualification: "" }
);
assert.deepEqual(
  board.parseBoardHash(
    "#board?status=announced&qualification=legacy-pre-grant",
    taxonomy
  ),
  {
    category: "",
    variant: "",
    status: "announced",
    qualification: "legacy-pre-grant",
  }
);

assert.equal(board.serializeBoardHash({}), "#board");
assert.equal(board.serializeBoardHash(emptyHash), "#board");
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
  board.serializeBoardHash({ status: "live", qualification: "platform-granted" }),
  "#board?status=live&qualification=platform-granted"
);
const roundtrip = board.parseBoardHash(
  board.serializeBoardHash({
    category: "fleet",
    variant: "quota-fleet",
    status: "closed",
    qualification: "legacy-pre-grant",
  }),
  taxonomy
);
assert.deepEqual(roundtrip, {
  category: "fleet",
  variant: "quota-fleet",
  status: "closed",
  qualification: "legacy-pre-grant",
});

assert.equal(board.safeHref(""), "#");
assert.equal(board.safeHref(null), "#");
assert.equal(board.safeHref("https://example.com/a?b=c"), "https://example.com/a?b=c");
assert.equal(board.safeHref("http://example.com"), "http://example.com");
assert.equal(board.safeHref("data/run-x.json"), "data/run-x.json");
assert.equal(board.safeHref("./docs/x"), "./docs/x");
assert.equal(board.safeHref("/speedrun/x"), "/speedrun/x");
assert.equal(board.safeHref("#board"), "#board");
for (const unsafe of [
  "javascript:alert(1)",
  "JavaScript:alert(1)",
  "java script:alert(1)",
  "java\tscript:alert(1)",
  "java\nscript:alert(1)",
  "javascript\u0000:alert(1)",
  "data:text/html,<script>alert(1)</script>",
  "vbscript:msgbox(1)",
  "file:///etc/passwd",
  "//evil.example/x",
  "  //evil.example/x",
  "/ /evil.example/x",
  "\\\\evil.example\\x",
  "https://ok.example/\npath",
  "https://ok.example/\u0000path",
  "http:/single-slash",
]) {
  assert.equal(board.safeHref(unsafe), "#", `unsafe href must be rejected: ${JSON.stringify(unsafe)}`);
}
"""


class _StaticParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.ids: dict[str, tuple[str, dict[str, str]]] = {}
        self.meta: dict[str, str] = {}
        self.links: list[dict[str, str]] = []
        self.title_parts: list[str] = []
        self._stack: list[tuple[str, str | None]] = []
        self._text_by_id: dict[str, list[str]] = {}
        self._noscript_depth = 0
        self.noscript_parts: list[str] = []
        self._in_title = False
        self._th_parts: list[str] | None = None
        self._th_attrs: dict[str, str] = {}
        self.headers: list[tuple[str, dict[str, str]]] = []
        self._caption_parts: list[str] | None = None
        self.caption = ""
        self.caption_attrs: dict[str, str] = {}

    def _record_void_meta(self, tag: str, attr_map: dict[str, str]) -> None:
        if tag == "meta":
            key = attr_map.get("property") or attr_map.get("name")
            if key:
                self.meta[key] = attr_map.get("content", "")
        elif tag == "link":
            self.links.append(attr_map)

    def handle_starttag(self, tag, attrs):
        attr_map = {name: value if value is not None else "" for name, value in attrs}
        self.tags.append((tag, attr_map))
        element_id = attr_map.get("id")
        if element_id is not None:
            self.ids[element_id] = (tag, attr_map)
            self._text_by_id.setdefault(element_id, [])
        self._record_void_meta(tag, attr_map)
        if tag == "title":
            self._in_title = True
        if tag == "noscript":
            self._noscript_depth += 1
        if tag == "th":
            self._th_parts = []
            self._th_attrs = attr_map
        if tag == "caption":
            self._caption_parts = []
            self.caption_attrs = attr_map
        if tag not in VOID_TAGS:
            self._stack.append((tag, element_id))

    def handle_startendtag(self, tag, attrs):
        attr_map = {name: value if value is not None else "" for name, value in attrs}
        self.tags.append((tag, attr_map))
        element_id = attr_map.get("id")
        if element_id is not None:
            self.ids[element_id] = (tag, attr_map)
            self._text_by_id.setdefault(element_id, [])
        self._record_void_meta(tag, attr_map)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "noscript" and self._noscript_depth:
            self._noscript_depth -= 1
        if tag == "th" and self._th_parts is not None:
            self.headers.append(("".join(self._th_parts).strip(), self._th_attrs))
            self._th_parts = None
        if tag == "caption" and self._caption_parts is not None:
            self.caption = "".join(self._caption_parts).strip()
            self._caption_parts = None
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                del self._stack[index:]
                return

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
        if self._noscript_depth:
            self.noscript_parts.append(data)
        if self._th_parts is not None:
            self._th_parts.append(data)
        if self._caption_parts is not None:
            self._caption_parts.append(data)
        for _, element_id in self._stack:
            if element_id is not None:
                self._text_by_id[element_id].append(data)

    def feed_with_ids(self, html_text: str) -> None:
        self.feed(html_text)
        self.close()

    def id_text(self, element_id: str) -> str:
        return "".join(self._text_by_id.get(element_id, [])).strip()


class _DomNode:
    __slots__ = ("tag", "attrs", "children", "text_parts", "parent")

    def __init__(self, tag: str, attrs: dict[str, str], parent: "_DomNode | None" = None):
        self.tag = tag
        self.attrs = attrs
        self.children: list[_DomNode] = []
        self.text_parts: list[str] = []
        self.parent = parent

    def text(self) -> str:
        parts: list[str] = []
        for child in self.children:
            if child.tag == "#text":
                parts.append("".join(child.text_parts))
            else:
                parts.append(child.text())
        return "".join(parts)

    def iter(self):
        for child in self.children:
            if child.tag == "#text":
                continue
            yield child
            yield from child.iter()


class _DomParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _DomNode("#document", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        attr_map = {name: value if value is not None else "" for name, value in attrs}
        node = _DomNode(tag, attr_map, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        attr_map = {name: value if value is not None else "" for name, value in attrs}
        node = _DomNode(tag, attr_map, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        node = _DomNode("#text", {}, self.stack[-1])
        node.text_parts.append(data)
        self.stack[-1].children.append(node)


def parse_dom(html_text: str) -> _DomNode:
    parser = _DomParser()
    parser.feed(html_text)
    parser.close()
    return parser.root


def find_by_id(root: _DomNode, element_id: str) -> _DomNode | None:
    for node in root.iter():
        if node.attrs.get("id") == element_id:
            return node
    return None


def find_all(root: _DomNode, *, tag: str | None = None, cls: str | None = None):
    result = []
    for node in root.iter():
        if tag is not None and node.tag != tag:
            continue
        if cls is not None and cls not in node.attrs.get("class", "").split():
            continue
        result.append(node)
    return result


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def is_plain_object(value) -> bool:
    return value is not None and isinstance(value, dict)


def qualification_of(run: dict) -> str:
    sm = run.get("standard_metrics") if isinstance(run.get("standard_metrics"), dict) else {}
    granted = sm.get("subscription_granted", run.get("subscription_granted"))
    source = sm.get("subscription_grant_source", run.get("subscription_grant_source"))
    return "platform-granted" if granted is True and source == "platform" else "legacy-pre-grant"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class PageStaticContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = INDEX_HTML.read_text(encoding="utf-8")
        cls.main_js = MAIN_JS.read_text(encoding="utf-8")
        cls.board_js = BOARD_JS.read_text(encoding="utf-8")
        parser = _StaticParser()
        parser.feed_with_ids(cls.html)
        cls.parser = parser

    def test_board_filter_and_table_markup(self):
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
        self.assertFalse(required_ids - set(self.parser.ids))
        _, status_group = self.parser.ids["board-status-chips"]
        self.assertEqual(status_group.get("role"), "group")
        self.assertEqual(status_group.get("aria-label"), "Filter by status")
        _, qual_group = self.parser.ids["board-qualification-chips"]
        self.assertEqual(qual_group.get("role"), "group")
        self.assertEqual(qual_group.get("aria-label"), "Filter by qualification")
        _, notice = self.parser.ids["board-archive-notice"]
        self.assertEqual(notice.get("role"), "status")
        self.assertIn("hidden", notice)
        self.assertIn("board-archive-notice", notice.get("class", ""))
        _, warning = self.parser.ids["data-warning"]
        self.assertEqual(warning.get("role"), "alert")
        self.assertIn("hidden", warning)
        self.assertIn("data-warning", warning.get("class", ""))
        _, filter_status = self.parser.ids["board-filter-status"]
        self.assertEqual(filter_status.get("aria-live"), "polite")

        headers = [text for text, _ in self.parser.headers]
        self.assertEqual(headers, BOARD_HEADERS)
        for _, attrs in self.parser.headers:
            self.assertEqual(attrs.get("scope"), "col")
        self.assertEqual(self.parser.caption, "Token Speedrun runs with standard metrics")
        self.assertIn("visually-hidden", self.parser.caption_attrs.get("class", ""))

        wraps = [
            attrs
            for tag, attrs in self.parser.tags
            if tag == "div" and "board-wrap" in attrs.get("class", "").split()
        ]
        self.assertEqual(len(wraps), 1)
        self.assertEqual(wraps[0].get("role"), "region")
        self.assertEqual(wraps[0].get("aria-label"), "Runs table")
        self.assertEqual(wraps[0].get("tabindex"), "0")

    def test_hero_placeholders_seo_and_noscript(self):
        for element_id in (
            "hero-n-runs",
            "hero-mint-burn",
            "hero-total-saved",
            "hero-live-pct",
        ):
            self.assertEqual(self.parser.id_text(element_id), "—", element_id)

        title = "".join(self.parser.title_parts).lower()
        self.assertIn("report", title)
        self.assertIn("rubric", title)
        description = self.parser.meta.get("description", "").lower()
        self.assertIn("report", description)
        self.assertIn("rubric", description)
        self.assertEqual(self.parser.meta.get("og:site_name"), "Token Speedrun")
        self.assertEqual(self.parser.meta.get("og:locale"), "en_US")
        self.assertEqual(self.parser.meta.get("og:type"), "website")
        self.assertIn("report", self.parser.meta.get("og:title", "").lower())
        self.assertIn("rubric", self.parser.meta.get("og:description", "").lower())
        self.assertEqual(self.parser.meta.get("twitter:card"), "summary")
        self.assertIn("report", self.parser.meta.get("twitter:title", "").lower())
        self.assertIn("rubric", self.parser.meta.get("twitter:description", "").lower())
        self.assertEqual(
            self.parser.meta.get("og:url"), "https://ds4cc.com/speedrun/"
        )

        self.assertTrue(
            any(
                link.get("rel") == "canonical"
                and link.get("href") == "https://ds4cc.com/speedrun/"
                for link in self.parser.links
            )
        )
        self.assertTrue(
            any(
                link.get("rel") == "icon" and link.get("href") == "data:,"
                for link in self.parser.links
            ),
            "favicon data link missing",
        )

        noscript = normalize_ws(" ".join(self.parser.noscript_parts))
        self.assertEqual(self.html.lower().count("<noscript"), 2)
        for token in ("9 runs", "6 categories", "8 variants", "90.75", "JavaScript", "live data"):
            self.assertIn(token, noscript)
        for panel_id in ("metrics-report", "rubric"):
            section_start = self.html.index(f'id="{panel_id}"')
            section_end = self.html.find("</section>", section_start)
            self.assertIn("<noscript>", self.html[section_start:section_end])

    def test_updated_copy_and_limits(self):
        self.assertIn(
            "7 self-paid + 2 free-tier · 0 platform grants · not a grant",
            self.html,
        )
        self.assertNotIn("paid oauth · not a grant", self.html.lower())
        self.assertIn("<strong>Bounty strip:</strong> the closed SWE-2 groknight bounty run", self.html)
        self.assertNotIn("<strong>Featured:</strong> the closed SWE-2", self.html)
        self.assertIn("Aug 24 → Aug 28", self.html)
        self.assertNotIn("Aug 24 → Aug 25 |", self.html)
        self.assertIn('<a href="#limits">5h ≈ 25–27% of weekly</a>', self.html)
        self.assertIn('<h2 id="limits-title">Kimi 5h ≈ 25–27% of weekly</h2>', self.html)
        limits_start = self.html.index('id="limits"')
        limits_end = self.html.index("</section>", limits_start)
        limits_text = normalize_ws(self.html[limits_start:limits_end])
        self.assertIn("~25–27%", limits_text)
        self.assertIn("one-quarter of the weekly quota", limits_text)
        self.assertNotIn("one-fifth", limits_text)
        self.assertNotIn("20% of weekly", limits_text)
        subs_start = self.html.index('id="subsidize"')
        subs_end = self.html.index("</section>", subs_start)
        subs_text = normalize_ws(self.html[subs_start:subs_end])
        self.assertIn("operator-paid or free-tier", subs_text)
        self.assertIn("never vendor grants", subs_text)
        self.assertNotIn("These live rows were", subs_text)

    def test_main_js_dynamic_imports_resilience_and_evidence(self):
        self.assertRegex(
            self.main_js,
            r"""from\s+["']\./board\.js["']""",
        )
        for symbol in ("qualificationOf", "isLegacyEvidenceRun", "safeHref"):
            self.assertRegex(self.main_js, rf"\b{symbol}\b")
            self.assertRegex(self.board_js, rf"export\s+function\s+{symbol}\b")
        self.assertNotRegex(
            self.main_js,
            r"""from\s+["'][^"']*report(?:-ui)?\.js["']""",
            "report modules must not be statically imported by main.js",
        )
        self.assertIn('import("./report.js")', self.main_js)
        self.assertIn('import("./report-ui.js")', self.main_js)
        for token in (
            "panel-error",
            '"alert"',
            "data/improvement-ledger.jsonl",
            "loadLedgerSoft",
            "data-warning",
            "board-archive-notice",
            "board-status-chips",
            "board-qualification-chips",
            "board-qual",
            "run-source",
            "data-label",
            "_sourcePath",
            "hashchange",
            "scrollIntoView",
            "replaceState",
            "No featured run",
            "No live strip run",
            "No runs loaded.",
            "No runs match these filters.",
            "manifest unavailable",
            "taxonomy unavailable — derived from runs",
            "skipped run",
        ):
            self.assertIn(token, self.main_js)
        self.assertNotIn(".at(-1)", self.main_js)
        self.assertRegex(
            self.main_js,
            r"renderRubricPanel\(\{[\s\S]{0,200}?ledger",
            "ledger must be passed to renderRubricPanel",
        )
        self.assertRegex(
            self.main_js,
            r"Promise\.all\(\[[\s\S]{0,400}?liveCurve[\s\S]{0,200}?cursorCurve",
            "live and cursor curves must be fetched in parallel",
        )

    @unittest.skipUnless(NODE, "node executable not found")
    def test_board_js_node_contract(self):
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", NODE_HARNESS],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "BOARD_JS": str(BOARD_JS)},
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"board.js contract harness failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    @unittest.skipUnless(NODE, "node executable not found")
    def test_node_syntax_check(self):
        for path in (MAIN_JS, BOARD_JS):
            proc = subprocess.run(
                [NODE, "--check", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{path.name}: {proc.stderr}")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def make_handler(scenario: str):
    class Handler(_QuietHandler):
        def _send_json(self, payload) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _not_found(self) -> None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if scenario == "report404" and path == "/speedrun/report.js":
                self._not_found()
                return
            if path == "/speedrun/data/categories.json" and scenario == "archive":
                data = load_json(TAXONOMY_PATH)
                data["categories"]["retired"] = {
                    "label": "Retired",
                    "description": "Deprecated category.",
                    "order": 90,
                    "status": "deprecated",
                    "aliases": ["old"],
                    "deprecated_at": "2026-12-16",
                    "deprecation_reason": "Retired category.",
                    "replaced_by": "fleet",
                    "variants": {
                        "old-variant": {
                            "label": "Old variant",
                            "description": "Old variant.",
                            "order": 10,
                            "status": "active",
                            "aliases": [],
                        }
                    },
                }
                data["categories"]["upcoming"] = {
                    "label": "Upcoming",
                    "description": "Proposed category.",
                    "order": 95,
                    "status": "proposed",
                    "aliases": [],
                    "variants": {
                        "planned": {
                            "label": "Planned",
                            "description": "Planned variant.",
                            "order": 10,
                            "status": "proposed",
                            "aliases": [],
                        }
                    },
                }
                data["categories"]["fleet"]["variants"]["retired-fleet"] = {
                    "label": "Retired fleet",
                    "description": "Deprecated variant.",
                    "order": 40,
                    "status": "deprecated",
                    "aliases": ["old-fleet"],
                    "deprecated_at": "2026-12-16",
                    "deprecation_reason": "Retired variant.",
                    "replaced_by": "quota-fleet",
                }
                self._send_json(data)
                return
            if path == "/speedrun/data/categories.json" and scenario == "fallback":
                self._send_json({"categories": []})
                return
            if path == "/speedrun/data/manifest.json" and scenario == "manifest404":
                self._not_found()
                return
            if path == "/speedrun/data/manifest.json" and scenario == "empty":
                self._send_json(
                    {
                        "runs": [],
                        "featured_run_id": "missing-featured",
                        "live_strip_run_id": "missing-live",
                    }
                )
                return
            if path == "/speedrun/data/categories.json" and scenario == "empty":
                self._send_json({"qualification": "rule", "categories": {}})
                return
            if scenario in {"archive", "fallback"} and path.endswith(
                "/run-codex-ultra-oauth-20x-2026-08-24.json"
            ):
                self._not_found()
                return
            super().do_GET()

    return Handler


class _LocalServer:
    def __init__(self, scenario: str):
        self.scenario = scenario
        self.server = None
        self.thread = None

    def __enter__(self):
        handler = functools.partial(make_handler(self.scenario), directory=str(ROOT))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return f"http://127.0.0.1:{self.server.server_address[1]}/speedrun/index.html"

    def __exit__(self, exc_type, exc, tb):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.thread:
            self.thread.join(timeout=5)


def dump_dom(url: str) -> _DomNode:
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
        raise AssertionError(f"chromium --dump-dom failed:\n{proc.stderr}")
    return parse_dom(proc.stdout)


@unittest.skipUnless(CHROMIUM, "headless chromium/chrome binary not found")
class ChromiumPageSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json(MANIFEST_PATH)
        cls.taxonomy = load_json(TAXONOMY_PATH)
        cls.runs = [
            load_json(DATA / rel.removeprefix("data/"))
            for rel in cls.manifest["runs"]
        ]
        cls.runs_by_id = {run["id"]: run for run in cls.runs}

    def test_board_filters_evidence_and_4key_deep_link(self):
        with _LocalServer("normal") as url:
            dom = dump_dom(url)
        rows = [
            node
            for node in find_all(dom, tag="tr")
            if "data-run-id" in node.attrs
        ]
        self.assertEqual(len(rows), len(self.runs))
        labels = [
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
        source_by_id = {
            run_id: path
            for path, run_id in (
                (rel, run["id"]) for rel, run in zip(self.manifest["runs"], self.runs)
            )
        }
        for row in rows:
            cells = [child for child in row.children if child.tag == "td"]
            self.assertEqual(len(cells), 11)
            self.assertEqual([cell.attrs.get("data-label") for cell in cells], labels)
            run_id = row.attrs["data-run-id"]
            quals = find_all(row, cls="board-qual")
            self.assertEqual(len(quals), 1)
            expected_qual = qualification_of(self.runs_by_id[run_id])
            self.assertEqual(quals[0].attrs.get("data-qualification"), expected_qual)
            expected_text = (
                "platform-granted"
                if expected_qual == "platform-granted"
                else "legacy pre-grant"
            )
            self.assertEqual(quals[0].text().strip(), expected_text)
            sources = find_all(row, cls="run-source")
            self.assertEqual(len(sources), 1)
            self.assertEqual(sources[0].attrs.get("href"), source_by_id[run_id])
            self.assertEqual(sources[0].text().strip(), "JSON")

        status_chips = find_all(find_by_id(dom, "board-status-chips"), tag="button")
        self.assertEqual(
            [chip.attrs.get("data-status") for chip in status_chips],
            ["", "closed", "live", "announced"],
        )
        self.assertEqual(status_chips[0].attrs.get("aria-pressed"), "true")
        qual_chips = find_all(find_by_id(dom, "board-qualification-chips"), tag="button")
        self.assertEqual(
            [chip.attrs.get("data-qualification") for chip in qual_chips],
            ["", "platform-granted", "legacy-pre-grant"],
        )
        self.assertTrue(any("Platform-granted (0)" in chip.text() for chip in qual_chips))
        for chip in status_chips + qual_chips:
            self.assertIn(chip.attrs.get("aria-pressed"), {"true", "false"})

        self.assertEqual(normalize_ws(find_by_id(dom, "hero-n-runs").text()), str(len(self.runs)))
        self.assertNotEqual(normalize_ws(find_by_id(dom, "hero-live-pct").text()), "—")
        self.assertIn(
            "Token Speedrun runs with standard metrics",
            normalize_ws(find_by_id(dom, "board").text()),
        )
        warning = find_by_id(dom, "data-warning")
        self.assertIn("hidden", warning.attrs)
        self.assertTrue(find_by_id(dom, "taxonomy-body").text().strip())
        self.assertTrue(find_by_id(dom, "metrics-report-body").text().strip())

        deep_hash = (
            "#board?category=fleet&variant=quota-fleet&status=closed"
            "&qualification=legacy-pre-grant"
        )
        with _LocalServer("normal") as url:
            deep = dump_dom(url + deep_hash)
        deep_rows = [
            node
            for node in find_all(deep, tag="tr")
            if "data-run-id" in node.attrs
        ]
        self.assertEqual(len(deep_rows), len(self.runs))
        visible = {
            row.attrs["data-run-id"]
            for row in deep_rows
            if "hidden" not in row.attrs
        }
        expected_visible = {
            run["id"]
            for run in self.runs
            if run.get("category") == "fleet"
            and run.get("category_variant") == "quota-fleet"
            and run.get("status") == "closed"
            and qualification_of(run) == "legacy-pre-grant"
        }
        self.assertTrue(expected_visible)
        self.assertEqual(visible, expected_visible)
        self.assertEqual(
            normalize_ws(find_by_id(deep, "board-filter-status").text()),
            f"Showing {len(expected_visible)} of {len(self.runs)} runs",
        )
        deep_status_chips = find_all(find_by_id(deep, "board-status-chips"), tag="button")
        pressed = {
            chip.attrs.get("data-status")
            for chip in deep_status_chips
            if chip.attrs.get("aria-pressed") == "true"
        }
        self.assertEqual(pressed, {"closed"})
        deep_qual_chips = find_all(
            find_by_id(deep, "board-qualification-chips"), tag="button"
        )
        pressed = {
            chip.attrs.get("data-qualification")
            for chip in deep_qual_chips
            if chip.attrs.get("aria-pressed") == "true"
        }
        self.assertEqual(pressed, {"legacy-pre-grant"})
        notice = find_by_id(deep, "board-archive-notice")
        self.assertIn("hidden", notice.attrs)

    def test_degraded_report_import_keeps_board_and_other_panels(self):
        with _LocalServer("report404") as url:
            dom = dump_dom(url)
        rows = [
            node for node in find_all(dom, tag="tr") if "data-run-id" in node.attrs
        ]
        self.assertEqual(len(rows), len(self.runs))
        for host_id in ("metrics-report-body", "rubric-body"):
            host = find_by_id(dom, host_id)
            errors = find_all(host, cls="panel-error")
            self.assertEqual(len(errors), 1, host_id)
            self.assertEqual(errors[0].attrs.get("role"), "alert")
            self.assertTrue(errors[0].text().strip())
        self.assertNotIn("Loading", normalize_ws(find_by_id(dom, "run-title").text()))
        self.assertTrue(find_by_id(dom, "run-summary").text().strip())
        self.assertNotIn("loading", find_by_id(dom, "live-title").text().lower())
        self.assertTrue(find_by_id(dom, "cursor-summary").text().strip())
        self.assertTrue(find_by_id(dom, "taxonomy-body").text().strip())
        self.assertIn("hidden", find_by_id(dom, "data-warning").attrs)

    def test_archive_notice_lifecycle_metadata_and_partial_data(self):
        with _LocalServer("archive") as url:
            dom = dump_dom(url + "#board?category=retired&variant=old-variant")
        rows = [
            node for node in find_all(dom, tag="tr") if "data-run-id" in node.attrs
        ]
        self.assertEqual(len(rows), len(self.runs) - 1)
        self.assertTrue(all("hidden" not in row.attrs for row in rows))
        notice = find_by_id(dom, "board-archive-notice")
        self.assertNotIn("hidden", notice.attrs)
        notice_text = notice.text()
        for token in (
            "deprecated",
            "Retired",
            "retired 2026-12-16",
            "Retired category.",
            "replaced by Fleet",
            "formerly old",
        ):
            self.assertIn(token, notice_text)

        warning = find_by_id(dom, "data-warning")
        self.assertNotIn("hidden", warning.attrs)
        warning_text = warning.text()
        self.assertIn(
            "skipped run data/run-codex-ultra-oauth-20x-2026-08-24.json",
            warning_text,
        )
        self.assertNotIn("taxonomy unavailable", warning_text)

        taxonomy_body = find_by_id(dom, "taxonomy-body")
        articles = find_all(taxonomy_body, tag="article")
        by_category = {node.attrs.get("data-category"): node for node in articles}
        self.assertIn("retired", by_category)
        retired = by_category["retired"]
        self.assertEqual(retired.attrs.get("data-category-status"), "deprecated")
        badges = find_all(retired, cls="taxonomy-badge")
        self.assertEqual(badges[0].attrs.get("data-status"), "deprecated")
        meta_text = " ".join(
            node.text() for node in find_all(retired, cls="taxonomy-meta")
        )
        self.assertIn("retired 2026-12-16 — Retired category.", meta_text)
        self.assertIn("replaced by Fleet", meta_text)
        self.assertIn("formerly old", meta_text)

        upcoming = by_category["upcoming"]
        self.assertEqual(upcoming.attrs.get("data-category-status"), "proposed")
        upcoming_badges = find_all(upcoming, cls="taxonomy-badge")
        self.assertEqual(upcoming_badges[0].attrs.get("data-status"), "proposed")

        retired_variants = [
            node
            for node in find_all(taxonomy_body, tag="li")
            if node.attrs.get("data-variant") == "retired-fleet"
        ]
        self.assertEqual(len(retired_variants), 1)
        variant = retired_variants[0]
        self.assertEqual(variant.attrs.get("data-variant-status"), "deprecated")
        self.assertEqual(variant.attrs.get("data-variant-count"), "0")
        variant_text = normalize_ws(variant.text())
        for token in (
            "0 runs",
            "deprecated",
            "retired 2026-12-16 — Retired variant.",
            "replaced by Quota fleet",
            "formerly old-fleet",
        ):
            self.assertIn(token, variant_text)
        self.assertIn("#metrics-glossary", str(find_all(taxonomy_body, tag="a")[0].attrs.get("href")))

        with _LocalServer("archive") as url:
            alias_dom = dump_dom(url + "#board?category=fleet&variant=old-fleet")
        alias_notice = find_by_id(alias_dom, "board-archive-notice")
        self.assertNotIn("hidden", alias_notice.attrs)
        alias_text = alias_notice.text()
        for token in (
            "Variant",
            "Retired fleet",
            "deprecated",
            "replaced by Quota fleet",
            "formerly old-fleet",
        ):
            self.assertIn(token, alias_text)

    def test_taxonomy_fallback_manifest_failure_and_empty_states(self):
        with _LocalServer("fallback") as url:
            dom = dump_dom(url)
        warning = find_by_id(dom, "data-warning")
        self.assertNotIn("hidden", warning.attrs)
        warning_text = warning.text()
        self.assertIn("taxonomy unavailable — derived from runs", warning_text)
        self.assertIn(
            "skipped run data/run-codex-ultra-oauth-20x-2026-08-24.json",
            warning_text,
        )
        rows = [
            node for node in find_all(dom, tag="tr") if "data-run-id" in node.attrs
        ]
        self.assertEqual(len(rows), len(self.runs) - 1)
        self.assertTrue(find_by_id(dom, "taxonomy-body").text().strip())

        with _LocalServer("manifest404") as url:
            failed = dump_dom(url)
        failed_warning = find_by_id(failed, "data-warning")
        self.assertNotIn("hidden", failed_warning.attrs)
        self.assertIn("manifest unavailable", failed_warning.text())
        self.assertEqual(normalize_ws(find_by_id(failed, "run-title").text()), "Board unavailable")
        run_summary = find_by_id(failed, "run-summary")
        self.assertIn("Failed to load board", run_summary.text())
        self.assertEqual(run_summary.attrs.get("role"), "alert")
        self.assertEqual(
            normalize_ws(find_by_id(failed, "live-title").text()),
            "Live strip unavailable",
        )
        self.assertEqual(
            normalize_ws(find_by_id(failed, "cursor-title").text()),
            "Cursor run unavailable",
        )
        self.assertEqual(
            normalize_ws(find_by_id(failed, "board-filter-status").text()),
            "Board unavailable",
        )
        board_empty = find_by_id(failed, "board-empty")
        self.assertNotIn("hidden", board_empty.attrs)
        self.assertIn("Board unavailable", board_empty.text())
        self.assertEqual(normalize_ws(find_by_id(failed, "hero-n-runs").text()), "—")
        for host_id in ("metrics-report-body", "rubric-body"):
            errors = find_all(find_by_id(failed, host_id), cls="panel-error")
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0].attrs.get("role"), "alert")

        with _LocalServer("empty") as url:
            empty = dump_dom(url)
        board_empty = find_by_id(empty, "board-empty")
        self.assertNotIn("hidden", board_empty.attrs)
        self.assertEqual(normalize_ws(board_empty.text()), "No runs loaded.")
        self.assertEqual(
            normalize_ws(find_by_id(empty, "board-filter-status").text()),
            "Showing 0 of 0 runs",
        )
        self.assertEqual(normalize_ws(find_by_id(empty, "hero-n-runs").text()), "—")
        self.assertEqual(
            normalize_ws(find_by_id(empty, "run-title").text()), "No featured run"
        )
        self.assertEqual(
            normalize_ws(find_by_id(empty, "live-title").text()),
            "No live strip run",
        )


if __name__ == "__main__":
    unittest.main()
