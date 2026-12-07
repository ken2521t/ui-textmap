import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ui_textmap.mapping import native_entry, snapshot, write_map


class MappingTests(unittest.TestCase):
    def test_native_entry_arabic_tashkeel_grapheme_clusters(self):
        text = "الشَّدَّةُ حِفْظٌ"
        entry = native_entry(
            text,
            role="TextView",
            path="0/1",
            bounds={"x": 0, "y": 0, "width": 100, "height": 30},
            origin="text",
            context=["Screen"],
            identifier="lbl",
        )
        chars = entry["characters"]
        self.assertEqual(
            [c["text"] for c in chars],
            ["ا", "ل", "شَّ", "دَّ", "ةُ", " ", "حِ", "فْ", "ظٌ"],
        )
        self.assertEqual(chars[0]["start"], 0)
        self.assertEqual(chars[-1]["end"], len(text))
        for prev, curr in zip(chars, chars[1:]):
            self.assertEqual(prev["end"], curr["start"])
        for ch in chars:
            self.assertEqual(text[ch["start"]:ch["end"]], ch["text"])
            self.assertIsNone(ch["rects"])

    def test_native_entry_complex_emoji_and_mixed_arabic(self):
        text = "مَرْحَبًا 🧑‍💻👨‍👩‍👧‍👦👋🏽🇸🇦"
        entry = native_entry(
            text,
            role="Button",
            path="0/2",
            bounds=None,
            origin="label",
            context=[],
        )
        clusters = [c["text"] for c in entry["characters"]]
        self.assertEqual(
            clusters,
            ["مَ", "رْ", "حَ", "بً", "ا", " ", "🧑‍💻", "👨‍👩‍👧‍👦", "👋🏽", "🇸🇦"],
        )
        for ch in entry["characters"]:
            self.assertEqual(text[ch["start"]:ch["end"]], ch["text"])
        self.assertEqual(entry["characters"][-4]["end"] - entry["characters"][-4]["start"], 3)
        self.assertEqual(entry["characters"][-3]["end"] - entry["characters"][-3]["start"], 7)

    def test_snapshot_structure(self):
        result = snapshot("android", {"name": "Home"}, "android-screen-pixels", [])
        self.assertEqual(
            result,
            {
                "schema_version": 1,
                "environment": "android",
                "screen": {"name": "Home"},
                "coordinate_space": "android-screen-pixels",
                "entries": [],
            },
        )

    def test_write_map_utf8_and_atomic_replace(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.json"
            dest.write_text("old-content", encoding="utf-8")
            data = snapshot(
                "web",
                {"title": "إعدادات"},
                "main-viewport-css-pixels",
                [native_entry("حِفظ 🧑‍💻", "button", "0/0", None, "dom-text", [])],
            )
            write_map(data, dest)
            raw = dest.read_text(encoding="utf-8")
            self.assertIn("حِفظ 🧑‍💻", raw)
            self.assertNotIn("\\u062d", raw)
            self.assertEqual(json.loads(raw), data)
            self.assertEqual(list(Path(tmp).iterdir()), [dest])

    def test_write_map_preserves_existing_file_on_serialization_error(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.json"
            dest.write_text('{"keep": true}\n', encoding="utf-8")
            bad = snapshot("web", {"title": "bad"}, "main-viewport-css-pixels", [{"x": float("nan")}])
            with self.assertRaises(ValueError):
                write_map(bad, dest)
            self.assertEqual(dest.read_text(encoding="utf-8"), '{"keep": true}\n')
            self.assertEqual(list(Path(tmp).iterdir()), [dest])

    def test_write_map_creates_missing_parent_directories(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "nested" / "maps" / "out.json"
            data = snapshot("source", {"paths": ["a.dart"]}, "source-code-offsets", [])
            write_map(data, dest)
            self.assertTrue(dest.is_file())
            self.assertEqual(json.loads(dest.read_text(encoding="utf-8")), data)
