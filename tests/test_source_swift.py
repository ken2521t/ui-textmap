import unittest

from ui_textmap.sources.swift import extract_swift


class SwiftSourceTests(unittest.TestCase):
    def test_swiftui_and_uikit_ui_vs_all_interpolations_and_extended_strings(self):
        code = """import SwiftUI

// Text("تعليق")
/* Text("تعليق /* متداخل */") */

struct SettingsView: View {
    let userName: String

    var body: some View {
        print("debug log")
        let key = "prefs_key"
        return VStack {
            Text("إعْدَادَاتُ الحِسَابِ")
            Text("مرحباً \\(userName)!")
            Button("حِفْظ التغييرات") {}
            Label("الإشعارات", systemImage: "bell")
            TextField("أدخل اسمك", text: .constant(""))
            Text(#"نص خام \\(notInterp)"#)
        }
        .navigationTitle("الرئيسية")
    }

    func configureUIKit(titleLabel: UILabel, saveBtn: UIButton, field: UITextField) {
        titleLabel.text = "الملف الشخصي"
        field.placeholder = "رقم الهاتف"
        saveBtn.setTitle("تأكيد", for: .normal)
    }
}
"""
        ui_entries = extract_swift(code, file="SettingsView.swift", mode="ui")
        self.assertEqual(
            [e["text"] for e in ui_entries],
            [
                "إعْدَادَاتُ الحِسَابِ",
                "مرحباً \\(userName)!",
                "حِفْظ التغييرات",
                "الإشعارات",
                "أدخل اسمك",
                "نص خام \\(notInterp)",
                "الرئيسية",
                "الملف الشخصي",
                "رقم الهاتف",
                "تأكيد",
            ],
        )

        interp = ui_entries[1]
        self.assertEqual(interp["language"], "swift")
        self.assertTrue(interp["has_interpolation"])
        self.assertEqual(interp["interpolations"], [{"raw": "\\(userName)", "expression": "userName", "kind": "expression", "start": 7, "end": 18}])
        self.assertEqual(interp["text"][7:18], "\\(userName)")

        raw_entry = ui_entries[5]
        self.assertEqual(raw_entry["origin"], "swift-raw-string")
        self.assertFalse(raw_entry["has_interpolation"])

        first = ui_entries[0]
        self.assertEqual(first["line"], 13)
        self.assertEqual(code[first["start_offset"] : first["end_offset"]], '"إعْدَادَاتُ الحِسَابِ"')

        all_entries = extract_swift(code, file="SettingsView.swift", mode="all")
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("debug log", all_texts)
        self.assertIn("prefs_key", all_texts)
        self.assertIn("bell", all_texts)
        self.assertNotIn("تعليق", all_texts)
        self.assertNotIn("تعليق /* متداخل */", all_texts)

    def test_swift_multiline_string_and_same_line_arabic_interpolation_offsets(self):
        code = (
            'let _ = "تجاهل"; let v = Text("مرحباً \\(الاسم) لديك \\(count)")\n'
            'let m = Text("""\n'
            'السطر الأول\n'
            'السطر الثاني \\(الاسم)\n'
            '""")\n'
        )
        entries = extract_swift(code, file="Multi.swift", mode="ui")
        self.assertEqual(len(entries), 2)

        first = entries[0]
        self.assertEqual(first["line"], 1)
        self.assertEqual(first["column"], 31)
        self.assertEqual(code[first["start_offset"] : first["end_offset"]], '"مرحباً \\(الاسم) لديك \\(count)"')
        self.assertEqual(
            [(it["raw"], it["start"], it["end"]) for it in first["interpolations"]],
            [("\\(الاسم)", 7, 15), ("\\(count)", 21, 29)],
        )
        for it in first["interpolations"]:
            self.assertEqual(first["text"][it["start"] : it["end"]], it["raw"])

        multi = entries[1]
        self.assertEqual(multi["origin"], "swift-multiline-string")
        self.assertEqual(multi["text"], "السطر الأول\nالسطر الثاني \\(الاسم)")
        self.assertTrue(multi["has_interpolation"])
        self.assertEqual(multi["interpolations"][0]["expression"], "الاسم")
