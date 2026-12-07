import unittest

from ui_textmap.sources.kotlin import extract_kotlin


class KotlinSourceTests(unittest.TestCase):
    def test_compose_and_views_ui_vs_all_with_interpolations_and_offsets(self):
        code = """package com.example.app

import android.util.Log
import androidx.compose.material3.Text

// Text("داخل تعليق")
/* Text("تعليق /* متداخل */") */

@Composable
fun ProfileScreen(userName: String, count: Int) {
    Log.d("Profile", "debug msg")
    println("console log")
    val tag = "internal"
    if (tag == "admin") {
        Toast.makeText(context, "مرحباً $userName، لديك ${count + 1} تنبيهات", Toast.LENGTH_SHORT).show()
    }
    Column {
        Text("إعْدَادَاتُ الحِسَابِ")
        TextField(
            value = tag,
            onValueChange = {},
            label = { Text("الاسم الكامل") },
            placeholder = { Text("أدخل اسمك") },
        )
        CustomCard(coverTitle = "ملخص النشاط", debugLabel = "card-1")
    }
    titleView.setText("عنوان قديم")
    subtitleView.hint = "وصف إضافي"
}
"""
        ui_entries = extract_kotlin(code, file="ProfileScreen.kt", mode="ui")
        self.assertEqual(
            [e["text"] for e in ui_entries],
            [
                "مرحباً $userName، لديك ${count + 1} تنبيهات",
                "إعْدَادَاتُ الحِسَابِ",
                "الاسم الكامل",
                "أدخل اسمك",
                "ملخص النشاط",
                "عنوان قديم",
                "وصف إضافي",
            ],
        )

        toast_entry = ui_entries[0]
        self.assertEqual(toast_entry["language"], "kotlin")
        self.assertEqual(toast_entry["role"], "makeText")
        self.assertTrue(toast_entry["has_interpolation"])
        self.assertEqual(
            [(it["expression"], it["kind"]) for it in toast_entry["interpolations"]],
            [("userName", "identifier"), ("count + 1", "expression")],
        )
        for it in toast_entry["interpolations"]:
            self.assertEqual(toast_entry["text"][it["start"] : it["end"]], it["raw"])

        heading = ui_entries[1]
        self.assertEqual(heading["line"], 18)
        self.assertEqual(code[heading["start_offset"] : heading["end_offset"]], '"إعْدَادَاتُ الحِسَابِ"')
        self.assertEqual(heading["characters"][0]["text"], "إ")

        all_entries = extract_kotlin(code, file="ProfileScreen.kt", mode="all")
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("debug msg", all_texts)
        self.assertIn("console log", all_texts)
        self.assertIn("internal", all_texts)
        self.assertIn("admin", all_texts)
        self.assertNotIn("داخل تعليق", all_texts)
        self.assertNotIn("تعليق /* متداخل */", all_texts)

    def test_kotlin_multiline_raw_string_and_same_line_arabic_interpolation_offsets(self):
        code = (
            'fun demo(الاسم: String, عدد: Int) {\n'
            '    val x = "تجاهل"; Text("مرحباً $الاسم، \\nالعدد ${عدد + 1}")\n'
            '    Text("""السطر الأول \\n حرفي\n'
            'السطر الثاني $الاسم""")\n'
            '}\n'
        )
        entries = extract_kotlin(code, file="Multi.kt", mode="ui")
        self.assertEqual(len(entries), 2)

        first = entries[0]
        self.assertEqual(first["line"], 2)
        self.assertEqual(first["column"], 27)
        self.assertEqual(code[first["start_offset"] : first["end_offset"]], '"مرحباً $الاسم، \\nالعدد ${عدد + 1}"')
        self.assertEqual(
            [(it["raw"], it["start"], it["end"]) for it in first["interpolations"]],
            [("$الاسم", 7, 13), ("${عدد + 1}", 22, 32)],
        )
        for it in first["interpolations"]:
            self.assertEqual(first["text"][it["start"] : it["end"]], it["raw"])

        multi = entries[1]
        self.assertEqual(multi["origin"], "kotlin-multiline-string")
        self.assertEqual(multi["text"], "السطر الأول \\n حرفي\nالسطر الثاني $الاسم")
        self.assertTrue(multi["has_interpolation"])
        self.assertEqual(multi["interpolations"][0]["expression"], "الاسم")
