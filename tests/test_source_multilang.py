from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ui_textmap import scan_source, scan_source_file
from ui_textmap.cli import main
from ui_textmap.sources import supported_extensions, supported_languages


class MultiLangSourceTests(unittest.TestCase):
    def test_all_expected_languages_and_extensions_are_registered(self):
        langs = supported_languages()
        self.assertEqual(
            langs,
            {
                "dart": (".dart",),
                "html": (".htm", ".html"),
                "javascript": (".js", ".jsx"),
                "kotlin": (".kt",),
                "python": (".py",),
                "svelte": (".svelte",),
                "swift": (".swift",),
                "typescript": (".ts", ".tsx"),
                "vue": (".vue",),
                "xml": (".xml",),
            },
        )
        for ext in (".dart", ".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".vue", ".svelte", ".xml", ".kt", ".swift", ".py"):
            self.assertIn(ext, supported_extensions())

    def test_mixed_language_directory_and_auto_excluded_build_dirs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Auto-excluded directories across ecosystems.
            for ignored_dir in ("node_modules", ".next", "dist", "build", ".venv", "__pycache__", ".dart_tool", ".gradle", "Pods", "DerivedData", "target", ".git"):
                d = root / ignored_dir
                d.mkdir()
                (d / "ignored.py").write_text('QLabel("يجب تجاهله")', encoding="utf-8")
                (d / "ignored.ts").write_text('const x = { title: "يجب تجاهله" };', encoding="utf-8")

            # Active project files across Web, Mobile, and Desktop languages.
            (root / "app.dart").write_text("Widget f() => Text('مرحباً Dart');", encoding="utf-8")
            (root / "Button.tsx").write_text("export const B = () => <button>حفظ TSX</button>;", encoding="utf-8")
            (root / "Page.vue").write_text("<template><h1>عنوان Vue</h1></template>", encoding="utf-8")
            (root / "Card.svelte").write_text("<p>نص Svelte</p>", encoding="utf-8")
            (root / "strings.xml").write_text('<resources><string name="ok">موافق XML</string></resources>', encoding="utf-8")
            (root / "View.kt").write_text('fun f() { Text("مرحباً Kotlin") }', encoding="utf-8")
            (root / "Screen.swift").write_text('let v = Text("مرحباً Swift")', encoding="utf-8")
            (root / "win.py").write_text('QLabel("مرحباً Python")', encoding="utf-8")

            snap = scan_source(root, mode="ui")
            self.assertEqual(snap["schema_version"], 1)
            self.assertEqual(snap["screen"]["files_scanned"], 8)
            self.assertEqual(
                snap["screen"]["languages"],
                ["dart", "kotlin", "python", "svelte", "swift", "typescript", "vue", "xml"],
            )
            texts = {e["text"] for e in snap["entries"]}
            self.assertEqual(
                texts,
                {
                    "مرحباً Dart",
                    "حفظ TSX",
                    "عنوان Vue",
                    "نص Svelte",
                    "موافق XML",
                    "مرحباً Kotlin",
                    "مرحباً Swift",
                    "مرحباً Python",
                },
            )
            self.assertNotIn("يجب تجاهله", texts)

            # Explicit file inside an auto-excluded dir is still scanned when targeted directly.
            explicit = scan_source_file(root / "node_modules" / "ignored.py")
            self.assertEqual([e["text"] for e in explicit["entries"]], ["يجب تجاهله"])

            # Filtering a directory scan by language alias (`ts` -> `typescript`).
            ts_only = scan_source(root, lang="ts")
            self.assertEqual(ts_only["screen"]["languages"], ["typescript"])
            self.assertEqual([e["text"] for e in ts_only["entries"]], ["حفظ TSX"])

    def test_cli_list_languages_help_and_lang_flag(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            main(["source", "--list-languages"])
        out = stdout.getvalue()
        for expected in ("dart: .dart", "typescript: .ts, .tsx", "vue: .vue", "kotlin: .kt", "swift: .swift", "python: .py", "xml: .xml"):
            self.assertIn(expected, out)

        help_out = io.StringIO()
        with redirect_stdout(help_out):
            with self.assertRaises(SystemExit) as ctx:
                main(["source", "--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("Supported languages:", help_out.getvalue())
        self.assertIn("--list-languages", help_out.getvalue())
        self.assertIn("--lang", help_out.getvalue())

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_text('QPushButton("تطبيق")', encoding="utf-8")
            (root / "App.jsx").write_text('export const A = () => <button>زر</button>;', encoding="utf-8")
            out_file = root / "out.json"
            with redirect_stdout(io.StringIO()):
                main(["source", str(root), "--lang", "py", "-o", str(out_file)])
            data = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(data["screen"]["languages"], ["python"])
            self.assertEqual([e["text"] for e in data["entries"]], ["تطبيق"])

            # Missing paths or -o without --list-languages raises usage exit.
            for bad_args in (["source"], ["source", str(root)]):
                with self.assertRaises(SystemExit) as bad_ctx:
                    with redirect_stdout(io.StringIO()):
                        import contextlib
                        with contextlib.redirect_stderr(io.StringIO()):
                            main(bad_args)
                self.assertNotEqual(bad_ctx.exception.code, 0)
