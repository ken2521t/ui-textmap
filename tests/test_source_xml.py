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

    def test_android_manifest_and_non_android_xml_produce_no_false_leaks(self):
        manifest = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <application android:label="تطبيقي" android:name=".App">
        <activity android:name=".MainActivity" android:exported="true" />
        <meta-data android:name="flutterEmbedding" android:value="2" />
    </application>
</manifest>
"""
        manifest_entries = extract_xml(manifest, file="AndroidManifest.xml", mode="ui")
        self.assertEqual([(e["identifier"], e["text"]) for e in manifest_entries], [("android:label", "تطبيقي")])

        ide_xml = """<?xml version="1.0" encoding="UTF-8"?>
<project version="4">
  <component name="TaskManager">
    <task id="LOCAL-00001" summary="Default task" title="Config">
      <changelist id="123" name="Changes" comment="ignored" />
    </task>
  </component>
</project>
"""
        self.assertEqual(extract_xml(ide_xml, file=".idea/workspace.xml", mode="ui"), [])
        all_ide = extract_xml(ide_xml, file=".idea/workspace.xml", mode="all")
        self.assertTrue(any(e["text"] == "Default task" for e in all_ide))

        line_xml = '<TextView android:id="@+id/t" android:text="العدد: %1$s عنصر" />\n'
        line_entries = extract_xml(line_xml, file="row.xml", mode="ui")
        self.assertEqual(len(line_entries), 1)
        self.assertEqual(line_entries[0]["column"], 44)
        self.assertEqual(line_xml[line_entries[0]["start_offset"] : line_entries[0]["end_offset"]], '"العدد: %1$s عنصر"')
        self.assertEqual(line_entries[0]["interpolations"], [{"raw": "%1$s", "expression": "1$s", "kind": "format", "start": 7, "end": 11}])
