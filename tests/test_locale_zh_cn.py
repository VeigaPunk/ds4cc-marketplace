import json
import re
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCALE = ROOT / "locales" / "zh-CN.json"


VERBATIM = {"code", "kbd"}


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags: Counter[tuple[str, tuple[tuple[str, str | None], ...]]] = Counter()
        self.verbatim: list[str] = []
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        self.tags[(tag, tuple(sorted(attrs)))] += 1
        if tag in VERBATIM:
            if not self._depth:
                self.verbatim.append("")
            self._depth += 1

    def handle_startendtag(self, tag, attrs):
        self.tags[(tag, tuple(sorted(attrs)))] += 1

    def handle_endtag(self, tag):
        if tag in VERBATIM and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._depth:
            self.verbatim[-1] += data


def parse(markup: str) -> _Tags:
    parser = _Tags()
    parser.feed(markup)
    parser.close()
    return parser


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


class ZhCnLocaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.locale = json.loads(LOCALE.read_text(encoding="utf-8"))

    def test_html_entries_keep_every_tag_and_attribute(self):
        # Links, ids and data attributes must survive translation unchanged; Chinese word order
        # may move a tag, so this compares the set of tags, not their order.
        for entry in self.locale["html"]:
            with self.subTest(original=entry["original"][:80]):
                self.assertEqual(parse(entry["text"]).tags, parse(entry["original"]).tags)

    def test_code_stays_verbatim(self):
        # Commands and identifiers in <code>/<kbd> are never translated.
        for entry in self.locale["html"]:
            with self.subTest(original=entry["original"][:80]):
                self.assertEqual(sorted(parse(entry["text"]).verbatim), sorted(parse(entry["original"]).verbatim))

    def test_originals_are_runtime_keys(self):
        # The page matches innerHTML with whitespace runs collapsed; any other form never matches.
        originals = [self.locale["title"]["original"]]
        originals += [entry["original"] for entry in self.locale["html"] + self.locale["attr"]]
        originals += self.locale["keep"]
        for original in originals:
            self.assertEqual(original, normalized(original))

    def test_each_original_has_one_meaning(self):
        html = [entry["original"] for entry in self.locale["html"]]
        attrs = [(entry["attr"], entry["original"]) for entry in self.locale["attr"]]
        self.assertEqual(len(html), len(set(html)))
        self.assertEqual(len(attrs), len(set(attrs)))
        self.assertFalse(set(html) & set(self.locale["keep"]))

    def test_entries_translate_something(self):
        entries = [self.locale["title"], *self.locale["html"], *self.locale["attr"]]
        for entry in entries:
            self.assertTrue(entry["text"].strip())
            self.assertNotEqual(entry["text"], entry["original"])
        for entry in self.locale["attr"]:
            self.assertIn(entry["attr"], {"placeholder", "title", "aria-label", "content"})


if __name__ == "__main__":
    unittest.main()
