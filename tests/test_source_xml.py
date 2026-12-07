import unittest

from ui_textmap.sources.xml_ui import extract_xml


class AndroidXmlSourceTests(unittest.TestCase):
    def test_android_layout_xml_ui_vs_all_and_reference_filtering(self):
        code = """<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:app="http://schemas.android.com/apk/res-auto"
    xmlns:tools="http://schemas.android.com/tools"
    android:layout_width="match_parent">
    <!-- تعليق تخطيط -->
    <TextView
        android:id="@+id/header"
        android:text="إعْدَادَاتُ الحِسَابِ"
        tools:text="Design Preview" />
    <EditText
        android:hint="أدخل بريدك الإلكتروني"
        app:emptyMessage="مطلوب" />
    <ImageView
        android:contentDescription="صورة الملف الشخصي"
        android:src="@drawable/avatar" />
    <Button
        android:text="@string/save_button"
        app:title="متابعة" />
</LinearLayout>
"""
        ui_entries = extract_xml(code, file="res/layout/activity_settings.xml", mode="ui")
        self.assertEqual(
            [e["text"] for e in ui_entries],
            ["إعْدَادَاتُ الحِسَابِ", "أدخل بريدك الإلكتروني", "مطلوب", "صورة الملف الشخصي", "متابعة"],
        )
        first = ui_entries[0]
        self.assertEqual(first["language"], "xml")
        self.assertEqual(first["origin"], "android-xml-attr")
        self.assertEqual(first["role"], "TextView")
        self.assertEqual(first["identifier"], "android:text")
        self.assertEqual(first["line"], 9)
        self.assertEqual(code[first["start_offset"] : first["end_offset"]], '"إعْدَادَاتُ الحِسَابِ"')

        all_entries = extract_xml(code, file="res/layout/activity_settings.xml", mode="all")
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("@string/save_button", all_texts)
        self.assertIn("Design Preview", all_texts)
        self.assertIn("match_parent", all_texts)
        self.assertNotIn("تعليق تخطيط", all_texts)

    def test_android_strings_xml_resources_and_printf_format_placeholders(self):
        code = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="app_name">تطبيقي</string>
    <string name="greeting">مرحباً %1$s، لديك %d رسائل بنسبة 50%%</string>
    <string-array name="roles">
        <item>مدير</item>
        <item>عضو</item>
    </string-array>
    <plurals name="items_count">
        <item quantity="one">عنصر واحد</item>
        <item quantity="other">%s عناصر</item>
    </plurals>
</resources>
"""
        entries = extract_xml(code, file="res/values/strings.xml", mode="ui")
        self.assertEqual(
            [e["text"] for e in entries],
            ["تطبيقي", "مرحباً %1$s، لديك %d رسائل بنسبة 50%%", "مدير", "عضو", "عنصر واحد", "%s عناصر"],
        )
        greeting = entries[1]
        self.assertEqual(greeting["identifier"], "greeting")
        self.assertTrue(greeting["has_interpolation"])
        self.assertEqual(
            [(it["raw"], it["kind"]) for it in greeting["interpolations"]],
            [("%1$s", "format"), ("%d", "format")],
        )
        for it in greeting["interpolations"]:
            self.assertEqual(greeting["text"][it["start"] : it["end"]], it["raw"])
