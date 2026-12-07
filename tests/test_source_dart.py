from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ui_textmap import scan_source, scan_source_file
from ui_textmap.sources import (
    get_extractor,
    register_extractor,
    require_extractor,
    supported_extensions,
)
from ui_textmap.sources.dart import extract_dart


class SourceRegistryTests(unittest.TestCase):
    def test_dart_extractor_is_registered_by_default(self):
        self.assertIn(".dart", supported_extensions())
        extractor = get_extractor("app/main.dart")
        self.assertIsNotNone(extractor)
        self.assertEqual(extractor.language, "dart")
        self.assertIsNone(get_extractor("app/main.xyz"))
        with self.assertRaises(ValueError):
            require_extractor("app/main.xyz")

    def test_register_custom_extractor_and_reject_duplicate_without_overwrite(self):
        class DummyExtractor:
            language = "dummy"
            extensions = (".dummy_lang_test",)
            default_exclude_dirs = ()
            default_exclude_globs = ()

            def extract(self, content, *, file, mode="ui"):
                return []

        class ReplacementExtractor(DummyExtractor):
            language = "dummy-v2"

        ext = ".dummy_lang_test"
        from ui_textmap import sources as sources_pkg

        try:
            register_extractor(ext, DummyExtractor())
            self.assertIn(ext, supported_extensions())
            self.assertEqual(get_extractor(f"file{ext}").language, "dummy")
            with self.assertRaises(ValueError):
                register_extractor(ext, ReplacementExtractor())
            register_extractor(ext, ReplacementExtractor(), overwrite=True)
            self.assertEqual(get_extractor(f"file{ext}").language, "dummy-v2")
        finally:
            sources_pkg._EXTRACTORS.pop(ext, None)


class DartExtractorTests(unittest.TestCase):
    def test_arabic_tashkeel_grapheme_clusters_and_exact_offsets(self):
        code = (
            "import 'package:flutter/material.dart';\n"
            "\n"
            "class ProfileScreen extends StatelessWidget {\n"
            "  Widget build(BuildContext context) {\n"
            "    return AppBar(title: const Text('حِفْظُ الإعْدَادَاتِ'));\n"
            "  }\n"
            "}\n"
        )
        entries = extract_dart(code, file="lib/profile.dart", mode="ui")
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["text"], "حِفْظُ الإعْدَادَاتِ")
        self.assertEqual(entry["file"], "lib/profile.dart")
        self.assertEqual(entry["line"], 5)
        self.assertEqual(entry["column"], 37)
        self.assertEqual(entry["path"], "lib/profile.dart:5:37")
        self.assertIsNone(entry["bounds"])
        self.assertEqual(code[entry["start_offset"] : entry["end_offset"]], "'حِفْظُ الإعْدَادَاتِ'")
        self.assertEqual(entry["role"], "Text")
        self.assertEqual(entry["context"], ["ProfileScreen", "build", "AppBar", "title", "Text"])
        self.assertFalse(entry["has_interpolation"])
        self.assertEqual(entry["interpolations"], [])
        self.assertEqual(
            [c["text"] for c in entry["characters"][:4]],
            ["حِ", "فْ", "ظُ", " "],
        )
        for ch in entry["characters"]:
            self.assertEqual(entry["text"][ch["start"] : ch["end"]], ch["text"])
            self.assertIsNone(ch["rects"])

    def test_string_forms_multiline_raw_escapes_and_adjacent(self):
        code = '''
Widget demo() {
  return Column(
    children: [
      Text('سطر أول'),
      Text("سطر ثانٍ\\u{1F600}"),
      Text(\'\'\'  
السطر الأول
السطر الثاني\'\'\'),
      Text("""نص
متعدد الأسطر"""),
      Text(r'نَصّ خام $notInterp \\n'),
      Text(r"""خام متعدد
$stillRaw"""),
      Text('الجزء الأول '
          /* تعليق بين الأجزاء */
          'الجزء الثاني $name'),
    ],
  );
}
'''
        entries = extract_dart(code, file="demo.dart", mode="ui")
        texts = [e["text"] for e in entries]
        self.assertEqual(
            texts,
            [
                "سطر أول",
                "سطر ثانٍ😀",
                "السطر الأول\nالسطر الثاني",
                "نص\nمتعدد الأسطر",
                r"نَصّ خام $notInterp \n",
                "خام متعدد\n$stillRaw",
                "الجزء الأول الجزء الثاني $name",
            ],
        )
        self.assertEqual(entries[2]["origin"], "dart-multiline-string")
        self.assertEqual(entries[4]["origin"], "dart-raw-string")
        self.assertFalse(entries[4]["has_interpolation"])
        self.assertEqual(entries[5]["origin"], "dart-raw-string")
        self.assertFalse(entries[5]["has_interpolation"])
        self.assertEqual(entries[6]["origin"], "dart-adjacent-string")
        self.assertTrue(entries[6]["has_interpolation"])
        self.assertEqual(
            entries[6]["interpolations"],
            [{"raw": "$name", "expression": "name", "kind": "identifier", "start": 25, "end": 30}],
        )
        adj = entries[6]
        self.assertEqual(adj["text"][adj["interpolations"][0]["start"] : adj["interpolations"][0]["end"]], "$name")

    def test_interpolation_nested_braces_and_escaped_dollar(self):
        code = r'''
Widget buildBanner(String user, Map data, int count) {
  return Column(
    children: [
      Text('السعر: \$50 للمستخدم $user'),
      Text('مسار: \\$user'),
      Text('لديك ${count + 1} عناصر في ${data["}"] ?? "القائمة"}'),
    ],
  );
}
'''
        entries = extract_dart(code, file="banner.dart", mode="ui")
        self.assertEqual(len(entries), 3)

        first = entries[0]
        self.assertEqual(first["text"], "السعر: $50 للمستخدم $user")
        self.assertTrue(first["has_interpolation"])
        self.assertEqual(len(first["interpolations"]), 1)
        self.assertEqual(first["interpolations"][0]["expression"], "user")
        self.assertEqual(
            first["text"][first["interpolations"][0]["start"] : first["interpolations"][0]["end"]],
            "$user",
        )

        second = entries[1]
        self.assertEqual(second["text"], "مسار: \\$user")
        self.assertTrue(second["has_interpolation"])
        self.assertEqual(second["interpolations"][0]["expression"], "user")

        third = entries[2]
        self.assertTrue(third["has_interpolation"])
        self.assertEqual(len(third["interpolations"]), 2)
        self.assertEqual(third["interpolations"][0]["expression"], "count + 1")
        self.assertEqual(third["interpolations"][1]["kind"], "expression")
        self.assertIn('data["}"]', third["interpolations"][1]["expression"])
        for interp in third["interpolations"]:
            self.assertEqual(third["text"][interp["start"] : interp["end"]], interp["raw"])

    def test_ui_mode_captures_widgets_and_named_args_while_ignoring_non_ui(self):
        code = """
import 'package:flutter/material.dart';
export 'helpers.dart' if (dart.library.io) 'helpers_io.dart';
part 'settings.g.dart';

// Text('داخل تعليق سطري')
/* Text('داخل تعليق /* متداخل */ كبير') */

@Deprecated('old screen')
class SettingsScreen extends StatelessWidget {
  Widget build(BuildContext context) {
    debugPrint('debug message');
    print('stdout log');
    final map = {'status': 'waiting'};
    final x = map['status'];
    return Scaffold(
      appBar: AppBar(title: const Text('الإعدادات')),
      body: Column(
        children: [
          Image.asset('assets/images/logo.png'),
          Text('/settings/account'),
          Text('https://example.com/help'),
          SelectableText('نص قابل للنسخ'),
          Tooltip(message: 'تلميح الحفظ', child: Icon(Icons.save)),
          RichText(text: const TextSpan(text: 'مرحباً')),
          TextField(
            decoration: const InputDecoration(
              labelText: 'الاسم',
              hintText: 'أدخل اسمك',
              helperText: 'الاسم الظاهر للآخرين',
              errorText: 'حقل مطلوب',
            ),
          ),
          ListTile(
            title: const Text('اللغة'),
            subtitle: Text(
              context.locale.languageCode == 'ar' ? 'العربية' : 'English',
            ),
          ),
          ElevatedButton.icon(
            onPressed: () {},
            icon: const Icon(Icons.send),
            label: const Text('إرسال'),
          ),
          FloatingActionButton.extended(
            onPressed: () {},
            tooltip: 'إضافة عنصر',
            label: const Text('جديد'),
          ),
          ConfirmDialog(
            title: 'تأكيد الحذف',
            confirmText: 'حذف',
            cancelText: 'إلغاء',
            semanticsLabel: 'حوار التأكيد',
          ),
          Text('عدد: ${[1, 2].join(', ')}'),
        ],
      ),
    );
  }
}
"""
        ui_entries = extract_dart(code, file="settings.dart", mode="ui")
        ui_texts = [e["text"] for e in ui_entries]
        self.assertEqual(
            ui_texts,
            [
                "الإعدادات",
                "نص قابل للنسخ",
                "تلميح الحفظ",
                "مرحباً",
                "الاسم",
                "أدخل اسمك",
                "الاسم الظاهر للآخرين",
                "حقل مطلوب",
                "اللغة",
                "العربية",
                "English",
                "إرسال",
                "إضافة عنصر",
                "جديد",
                "تأكيد الحذف",
                "حذف",
                "إلغاء",
                "حوار التأكيد",
                "عدد: ${[1, 2].join(', ')}",
            ],
        )

        hint_entry = next(e for e in ui_entries if e["text"] == "أدخل اسمك")
        self.assertEqual(hint_entry["role"], "InputDecoration")
        self.assertEqual(hint_entry["identifier"], "hintText")
        self.assertEqual(
            hint_entry["context"],
            ["SettingsScreen", "build", "Scaffold", "Column", "TextField", "decoration", "InputDecoration", "hintText"],
        )

        fab_tip = next(e for e in ui_entries if e["text"] == "إضافة عنصر")
        self.assertEqual(fab_tip["role"], "FloatingActionButton.extended")
        self.assertEqual(fab_tip["identifier"], "tooltip")
        self.assertIn("FloatingActionButton.extended", fab_tip["context"])

        all_entries = extract_dart(code, file="settings.dart", mode="all")
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("debug message", all_texts)
        self.assertIn("stdout log", all_texts)
        self.assertIn("assets/images/logo.png", all_texts)
        self.assertIn("/settings/account", all_texts)
        self.assertIn("https://example.com/help", all_texts)
        self.assertIn("waiting", all_texts)
        self.assertIn("ar", all_texts)
        self.assertIn("old screen", all_texts)
        self.assertNotIn("package:flutter/material.dart", all_texts)
        self.assertNotIn("helpers.dart", all_texts)
        self.assertNotIn("helpers_io.dart", all_texts)
        self.assertNotIn("settings.g.dart", all_texts)
        self.assertNotIn("داخل تعليق سطري", all_texts)
        self.assertNotIn("داخل تعليق /* متداخل */ كبير", all_texts)

    def test_directory_scanning_filters_and_explicit_generated_file(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".dart_tool").mkdir()
            (root / ".dart_tool" / "gen.dart").write_text("Widget f() => Text('ignored tool');", encoding="utf-8")
            (root / "build").mkdir()
            (root / "build" / "out.dart").write_text("Widget f() => Text('ignored build');", encoding="utf-8")
            (root / ".hidden").mkdir()
            (root / ".hidden" / "secret.dart").write_text("Widget f() => Text('مخفي');", encoding="utf-8")
            (root / "lib" / "models").mkdir(parents=True)
            (root / "lib" / "screens").mkdir(parents=True)
            (root / "lib" / "models" / "user.g.dart").write_text(
                "Widget f() => Text('generated g dart');", encoding="utf-8"
            )
            (root / "lib" / "models" / "user.freezed.dart").write_text(
                "Widget f() => Text('generated freezed');", encoding="utf-8"
            )
            (root / "lib" / "screens" / "home_screen.dart").write_text(
                "Widget f() => Text('الرئيسية');", encoding="utf-8"
            )
            (root / "lib" / "screens" / "home_test.dart").write_text(
                "Widget f() => Text('اختبار');", encoding="utf-8"
            )

            dir_snap = scan_source(root, mode="ui", exclude=["*_test.dart", ".hidden/*.dart"])
            self.assertEqual(dir_snap["schema_version"], 1)
            self.assertEqual(dir_snap["environment"], "source")
            self.assertEqual(dir_snap["coordinate_space"], "source-code-offsets")
            self.assertEqual(dir_snap["screen"]["languages"], ["dart"])
            self.assertEqual([e["text"] for e in dir_snap["entries"]], ["الرئيسية"])
            self.assertEqual(dir_snap["entries"][0]["file"], "lib/screens/home_screen.dart")

            only_snap = scan_source(root, only="./lib/screens/*_test.dart")
            self.assertEqual([e["text"] for e in only_snap["entries"]], ["اختبار"])

            explicit_g = scan_source_file(root / "lib" / "models" / "user.g.dart")
            self.assertEqual([e["text"] for e in explicit_g["entries"]], ["generated g dart"])

            path_gen = (p for p in [root / "lib" / "models" / "user.g.dart", root / "lib" / "screens" / "home_screen.dart"])
            explicit_list = scan_source(path_gen)
            self.assertEqual([e["text"] for e in explicit_list["entries"]], ["generated g dart", "الرئيسية"])
            self.assertEqual(len(explicit_list["screen"]["paths"]), 2)

    def test_validator_collection_control_flow_switch_expr_and_arrow_getter(self):
        code = """
class Demo extends StatelessWidget {
  Widget get headerTitle => const Text('العنوان');

  Widget form(bool showHelp, List<String> items, String status) {
    return Column(
      children: [
        if (showHelp) const Text('تلميح إضافي'),
        for (final item in items) ListTile(title: Text('عنصر')),
        Text(
          switch (status) {
            'ok' => 'تم',
            _ => 'غير معروف',
          },
        ),
        TextFormField(
          validator: (v) => v == null || v.isEmpty ? 'الرجاء إدخال قيمة' : null,
        ),
        TextFormField(
          validator: (v) {
            if (v == 'admin') {
              return 'اسم غير متاح';
            }
            return null;
          },
        ),
      ],
    );
  }
}
"""
        entries = extract_dart(code, file="form.dart", mode="ui")
        self.assertEqual(
            [e["text"] for e in entries],
            ["العنوان", "تلميح إضافي", "عنصر", "تم", "غير معروف", "الرجاء إدخال قيمة", "اسم غير متاح"],
        )
        self.assertEqual(entries[0]["context"], ["Demo", "Text", "headerTitle"])

    def test_example_settings_screen_dart_snapshot(self):
        example = Path(__file__).resolve().parent.parent / "examples" / "settings_screen.dart"
        snap = scan_source_file(example)
        self.assertEqual(snap["schema_version"], 1)
        self.assertEqual(snap["environment"], "source")
        self.assertEqual(snap["screen"]["files_scanned"], 1)
        self.assertEqual(
            [e["text"] for e in snap["entries"]],
            [
                "إعدادات الحساب",
                "مرحباً $userName، لديك ${unreadCount} تنبيهات",
                "اسم العرض",
                "أدخل اسمك",
                "حِفْظ التغييرات",
                "حِفْظ",
            ],
        )

    def test_error_handling_for_invalid_mode_and_unsupported_files(self):
        with TemporaryDirectory() as tmp:
            txt = Path(tmp) / "notes.txt"
            txt.write_text("hello", encoding="utf-8")
            with self.assertRaises(ValueError):
                scan_source_file(txt)
            with self.assertRaises(ValueError):
                scan_source(tmp, mode="invalid")
            with self.assertRaises(ValueError):
                scan_source([])
            with self.assertRaises(FileNotFoundError):
                scan_source(Path(tmp) / "missing.dart")

    def test_ui_named_argument_camel_case_suffixes_without_positional_leaks(self):
        code = """
Widget screen() {
  return Column(
    children: [
      _buildToggleRow('إعداد موضعي لا يجب تخمينه', true),
      PrintPreviewScreen(
        coverTitle: 'ذكرياتنا الجميلة',
        primaryButtonText: 'تأكيد الطباعة',
        emptyStateLabel: 'لا توجد صفحات',
        searchFieldHint: 'ابحث هنا',
        statusMessage: 'جاهز للطباعة',
        debugLabel: 'internal-tag',
        debugTitle: 'internal-title',
        debugMessage: 'internal-msg',
        routeName: '/preview',
      ),
    ],
  );
}
"""
        entries = extract_dart(code, file="preview.dart", mode="ui")
        self.assertEqual(
            [(e["identifier"], e["text"]) for e in entries],
            [
                ("coverTitle", "ذكرياتنا الجميلة"),
                ("primaryButtonText", "تأكيد الطباعة"),
                ("emptyStateLabel", "لا توجد صفحات"),
                ("searchFieldHint", "ابحث هنا"),
                ("statusMessage", "جاهز للطباعة"),
            ],
        )
