import unittest

from ui_textmap.sources.python_ui import extract_python


class PythonSourceTests(unittest.TestCase):
    def test_python_qt_tk_fstrings_arabic_byte_offsets_and_ignores(self):
        code = '''"""وصف الوحدة - docstring يجب تجاهله."""
import logging
from pathlib import Path

# QLabel("داخل تعليق")

class SettingsWindow:
    """توثيق الكلاس."""

    def build_ui(self, user_name, count):
        """توثيق الدالة."""
        print("stdout debug")
        logging.info("logger message")
        status = "pending"
        if status == "admin":
            return None
        العنوان = QLabel("إعْدَادَاتُ الحِسَابِ")
        msg = QLabel(f"مرحباً {user_name}، لديك {count + 1:>2} تنبيهات")
        btn = QPushButton("حِفْظ التغييرات")
        btn.setToolTip("اضغط للحفظ")
        field = CustomWidget(placeholder="أدخل اسمك", empty_message="لا توجد بيانات", debug_label="dbg")
        self.status_label.text = "جاهز"
        return (العنوان, msg, btn, field)
'''
        ui_entries = extract_python(code, file="settings_window.py", mode="ui")
        self.assertEqual(
            [e["text"] for e in ui_entries],
            [
                "إعْدَادَاتُ الحِسَابِ",
                "مرحباً {user_name}، لديك {count + 1:>2} تنبيهات",
                "حِفْظ التغييرات",
                "اضغط للحفظ",
                "أدخل اسمك",
                "لا توجد بيانات",
                "جاهز",
            ],
        )

        # Verify UTF-8 byte offsets from AST are mapped accurately to Python character offsets after Arabic identifier `العنوان`.
        first = ui_entries[0]
        self.assertEqual(first["language"], "python")
        self.assertEqual(first["role"], "QLabel")
        self.assertEqual(first["line"], 17)
        self.assertEqual(first["column"], 26)
        self.assertEqual(code[first["start_offset"] : first["end_offset"]], '"إعْدَادَاتُ الحِسَابِ"')
        self.assertEqual(first["context"], ["SettingsWindow", "build_ui", "QLabel"])

        fstr = ui_entries[1]
        self.assertEqual(fstr["origin"], "python-fstring")
        self.assertTrue(fstr["has_interpolation"])
        self.assertEqual(
            [(it["expression"], it["raw"]) for it in fstr["interpolations"]],
            [("user_name", "{user_name}"), ("count + 1", "{count + 1:>2}")],
        )
        for it in fstr["interpolations"]:
            self.assertEqual(fstr["text"][it["start"] : it["end"]], it["raw"])

        all_entries = extract_python(code, file="settings_window.py", mode="all")
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("stdout debug", all_texts)
        self.assertIn("logger message", all_texts)
        self.assertIn("pending", all_texts)
        self.assertIn("dbg", all_texts)
        self.assertNotIn("داخل تعليق", all_texts)

    def test_fstring_escaped_braces_and_slice_expressions(self):
        code = 'lbl = QLabel(f"القيمة {{ثابتة}}: {items[1:3]}")\n'
        entries = extract_python(code, file="slice.py", mode="ui")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["text"], "القيمة {ثابتة}: {items[1:3]}")
        self.assertEqual(
            entries[0]["interpolations"],
            [{"raw": "{items[1:3]}", "expression": "items[1:3]", "kind": "expression", "start": 16, "end": 28}],
        )

    def test_multiline_fstring_concatenation_dict_ignore_and_same_line_arabic_offsets(self):
        code = (
            'def build(الاسم, عدد):\n'
            '    meta = dict(text="بيان داخلي", title="عنوان غير واجهي")\n'
            '    الرسالة = QLabel(f"مرحباً {الاسم}، لديك {عدد}")\n'
            '    multi = QLabel(\n'
            '        f"السطر الأول {الاسم} "\n'
            '            f"السطر الثاني "\n'
            '          f"والعدد {عدد}"\n'
            '    )\n'
            '    triple = QPushButton("""نص\n'
            'متعدد الأسطر""")\n'
            '    return meta, الرسالة, multi, triple\n'
        )
        entries = extract_python(code, file="multi.py", mode="ui")
        self.assertEqual(
            [e["text"] for e in entries],
            [
                "مرحباً {الاسم}، لديك {عدد}",
                "السطر الأول {الاسم} السطر الثاني والعدد {عدد}",
                "نص\nمتعدد الأسطر",
            ],
        )
        inline = entries[0]
        self.assertEqual(inline["line"], 3)
        self.assertEqual(inline["column"], 22)
        self.assertEqual(code[inline["start_offset"] : inline["end_offset"]], 'f"مرحباً {الاسم}، لديك {عدد}"')
        for it in inline["interpolations"]:
            self.assertEqual(inline["text"][it["start"] : it["end"]], it["raw"])

        concat = entries[1]
        self.assertEqual(
            [(it["expression"], it["raw"]) for it in concat["interpolations"]],
            [("الاسم", "{الاسم}"), ("عدد", "{عدد}")],
        )
        for it in concat["interpolations"]:
            self.assertEqual(concat["text"][it["start"] : it["end"]], it["raw"])
