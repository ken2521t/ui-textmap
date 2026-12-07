from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ui_textmap.cli import main


class CliTests(unittest.TestCase):
    def test_mobile_subcommand_writes_json_output(self):
        with TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "screen.xml"
            out_path = Path(tmp) / "out.json"
            xml_path.write_text(
                '<hierarchy><node class="Button" text="حِفظ" bounds="[0,0][50,20]"/></hierarchy>',
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                main(["mobile", str(xml_path), "--platform", "android", "--screen", "Settings", "-o", str(out_path)])
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(data["environment"], "android")
            self.assertEqual(data["screen"]["name"], "Settings")
            self.assertEqual(data["entries"][0]["text"], "حِفظ")
            self.assertIn("1 text occurrences ->", stdout.getvalue())

    def test_web_subcommand_passes_options_and_writes_output(self):
        fake_result = {
            "schema_version": 1,
            "environment": "web",
            "screen": {"title": "T"},
            "coordinate_space": "main-viewport-css-pixels",
            "entries": [],
        }
        with TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "web.json"
            with patch("ui_textmap.cli.scan_web", return_value=fake_result) as mocked:
                with redirect_stdout(io.StringIO()):
                    main(["web", "https://example.com", "--wait-for", "#app", "--channel", "msedge", "-o", str(out_path)])
            mocked.assert_called_once_with("https://example.com", wait_for="#app", channel="msedge")
            self.assertEqual(json.loads(out_path.read_text(encoding="utf-8")), fake_result)

    def test_windows_subcommand_parses_hex_handle_and_title(self):
        fake_result = {
            "schema_version": 1,
            "environment": "windows",
            "screen": {"title": "App", "handle": 1234},
            "coordinate_space": "desktop-screen-pixels",
            "entries": [],
        }
        with TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "win.json"
            with patch("ui_textmap.cli.scan_window", return_value=fake_result) as mocked:
                with redirect_stdout(io.StringIO()):
                    main(["windows", "--handle", "0x4D2", "-o", str(out_path)])
                    main(["windows", "--title", "Notepad", "-o", str(out_path)])
            self.assertEqual(
                mocked.call_args_list,
                [
                    unittest.mock.call(1234, title=None),
                    unittest.mock.call(None, title="Notepad"),
                ],
            )

    def test_windows_subcommand_rejects_invalid_or_conflicting_arguments(self):
        for argv in (
            ["windows", "--handle", "not-a-number", "-o", "out.json"],
            ["windows", "-o", "out.json"],
            ["windows", "--handle", "123", "--title", "App", "-o", "out.json"],
        ):
            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    main(argv)
                self.assertNotEqual(ctx.exception.code, 0)

    def test_missing_dependency_exits_with_install_hint_for_web_and_windows_only(self):
        for cmd in ("web", "windows"):
            stderr = io.StringIO()
            target_patch = "ui_textmap.cli.scan_web" if cmd == "web" else "ui_textmap.cli.scan_window"
            argv = ["web", "https://example.com", "-o", "out.json"] if cmd == "web" else ["windows", "--title", "App", "-o", "out.json"]
            with patch(target_patch, side_effect=ImportError("missing dep")):
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        main(argv)
            self.assertEqual(ctx.exception.code, 1)
            self.assertIn(f"Install ui-textmap[{cmd}]", stderr.getvalue())

        with TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "screen.xml"
            xml_path.write_text("<hierarchy/>", encoding="utf-8")
            stderr = io.StringIO()
            with patch("ui_textmap.cli.scan_mobile_xml", side_effect=ImportError("unexpected import error")):
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        main(["mobile", str(xml_path), "--platform", "android", "-o", "out.json"])
            self.assertEqual(ctx.exception.code, 1)
            self.assertNotIn("Install ui-textmap[mobile]", stderr.getvalue())
            self.assertIn("mobile capture failed: unexpected import error", stderr.getvalue())

    def test_version_flag_and_module_entrypoint(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertRegex(stdout.getvalue().strip(), r"^ui-textmap \d+\.\d+\.\d+")

        proc = subprocess.run(
            [sys.executable, "-m", "ui_textmap", "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertRegex(proc.stdout.strip(), r"^ui-textmap \d+\.\d+\.\d+")

    def test_capture_failure_exits_with_error_message(self):
        stderr = io.StringIO()
        with patch("ui_textmap.cli.scan_web", side_effect=RuntimeError("no browser")):
            with redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as ctx:
                    main(["web", "https://example.com", "-o", "out.json"])
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("web capture failed: no browser", stderr.getvalue())

    def test_source_subcommand_scans_dart_file_and_directory_filters(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            screens = root / "screens"
            screens.mkdir()
            (screens / "home_screen.dart").write_text(
                "Widget f() { debugPrint('dbg'); return Text('مرحباً'); }\n",
                encoding="utf-8",
            )
            (screens / "home_test.dart").write_text(
                "Widget f() => Text('تجاهل');\n",
                encoding="utf-8",
            )
            out_ui = root / "ui.json"
            out_all = root / "all.json"

            stdout = io.StringIO()
            with redirect_stdout(stdout):
                main(["source", str(root), "--only", "screens/*.dart", "--exclude", "*_test.dart", "-o", str(out_ui)])
            ui_data = json.loads(out_ui.read_text(encoding="utf-8"))
            self.assertEqual(ui_data["environment"], "source")
            self.assertEqual([e["text"] for e in ui_data["entries"]], ["مرحباً"])
            self.assertIn("1 text occurrences ->", stdout.getvalue())

            with redirect_stdout(io.StringIO()):
                main(["source", str(screens / "home_screen.dart"), "--mode", "all", "-o", str(out_all)])
            all_data = json.loads(out_all.read_text(encoding="utf-8"))
            self.assertEqual([e["text"] for e in all_data["entries"]], ["dbg", "مرحباً"])

    def test_source_subcommand_fails_on_missing_path(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                main(["source", "nonexistent_file.dart", "-o", "out.json"])
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("source capture failed:", stderr.getvalue())
