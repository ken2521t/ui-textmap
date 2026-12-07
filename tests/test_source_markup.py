import unittest

from ui_textmap.sources.markup import extract_markup


class MarkupSourceTests(unittest.TestCase):
    def test_html_visible_text_attributes_and_inline_script_offsets(self):
        code = """<!DOCTYPE html>
<html lang="ar">
<head>
  <title>إعدادات النظام</title>
  <style>.hidden { content: 'تجاهل CSS'; }</style>
</head>
<body>
  <!-- تعليق HTML -->
  <h1>مرحباً بِكُمْ</h1>
  <input type="text" placeholder="ابحث هنا" value="ignored-val">
  <input type="submit" value="إرسال الطلب">
  <img src="logo.png" alt="الشعار">
  <script>
    console.log('ignored console');
    alert('تم الحفظ بنجاح');
  </script>
</body>
</html>
"""
        ui_entries = extract_markup(code, file="index.html", mode="ui", language="html")
        self.assertEqual(
            [e["text"] for e in ui_entries],
            ["إعدادات النظام", "مرحباً بِكُمْ", "ابحث هنا", "إرسال الطلب", "الشعار", "تم الحفظ بنجاح"],
        )
        script_entry = ui_entries[-1]
        self.assertEqual(script_entry["language"], "html")
        self.assertEqual(script_entry["line"], 15)
        self.assertEqual(code[script_entry["start_offset"] : script_entry["end_offset"]], "'تم الحفظ بنجاح'")

        all_entries = extract_markup(code, file="index.html", mode="all", language="html")
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("ignored console", all_texts)
        self.assertIn("ignored-val", all_texts)
        self.assertNotIn("تجاهل CSS", all_texts)
        self.assertNotIn("تعليق HTML", all_texts)

    def test_vue_sfc_mustache_interpolation_and_ts_script_offsets(self):
        code = """<template>
  <section aria-label="ملف المستخدم">
    <p>مرحباً {{ userName }}، لديك {{ unread + 1 }} رسائل</p>
    <input :placeholder="'أدخل بريدك'" :title="dynamicTitle" @click="save">
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue';
const msg = { bannerTitle: 'تحديث متاح' };
console.log('vue debug');
</script>
"""
        entries = extract_markup(code, file="UserCard.vue", mode="ui", language="vue")
        self.assertEqual(
            [e["text"] for e in entries],
            ["ملف المستخدم", "مرحباً {{ userName }}، لديك {{ unread + 1 }} رسائل", "أدخل بريدك", "تحديث متاح"],
        )
        interp_entry = entries[1]
        self.assertEqual(interp_entry["language"], "vue")
        self.assertEqual(interp_entry["origin"], "vue-text")
        self.assertTrue(interp_entry["has_interpolation"])
        self.assertEqual(
            [(it["expression"], it["raw"]) for it in interp_entry["interpolations"]],
            [("userName", "{{ userName }}"), ("unread + 1", "{{ unread + 1 }}")],
        )
        for it in interp_entry["interpolations"]:
            self.assertEqual(interp_entry["text"][it["start"] : it["end"]], it["raw"])

        ts_entry = entries[-1]
        self.assertEqual(ts_entry["line"], 10)
        self.assertEqual(code[ts_entry["start_offset"] : ts_entry["end_offset"]], "'تحديث متاح'")

    def test_svelte_control_blocks_and_brace_interpolation(self):
        code = """<script>
  import { onMount } from 'svelte';
  let name = 'سارة';
  const labels = { emptyHint: 'لا توجد نتائج' };
</script>

{#if ready}
  <button title="حِفْظ">مرحباً {name}!</button>
{:else}
  <p>جاري التحميل...</p>
{/if}
"""
        entries = extract_markup(code, file="Panel.svelte", mode="ui", language="svelte")
        self.assertEqual(
            [e["text"] for e in entries],
            ["لا توجد نتائج", "حِفْظ", "مرحباً {name}!", "جاري التحميل..."],
        )
        greeting = entries[2]
        self.assertEqual(greeting["language"], "svelte")
        self.assertEqual(greeting["origin"], "svelte-text")
        self.assertTrue(greeting["has_interpolation"])
        self.assertEqual(greeting["interpolations"], [{"raw": "{name}", "expression": "name", "kind": "expression", "start": 7, "end": 13}])
        self.assertEqual(code[greeting["start_offset"] : greeting["end_offset"]], "مرحباً {name}!")

    def test_same_line_arabic_and_multiple_interpolations_offsets(self):
        vue = '<template><p title="تلميح">أهلاً {{ first }} و {{ second }}!</p></template>\n'
        entries = extract_markup(vue, file="Line.vue", mode="ui", language="vue")
        self.assertEqual([e["text"] for e in entries], ["تلميح", "أهلاً {{ first }} و {{ second }}!"])
        p_entry = entries[1]
        self.assertEqual(p_entry["line"], 1)
        self.assertEqual(p_entry["column"], 28)
        self.assertEqual(vue[p_entry["start_offset"] : p_entry["end_offset"]], "أهلاً {{ first }} و {{ second }}!")
        self.assertEqual(
            [(it["start"], it["end"], it["expression"]) for it in p_entry["interpolations"]],
            [(6, 17, "first"), (20, 32, "second")],
        )
        for it in p_entry["interpolations"]:
            self.assertEqual(p_entry["text"][it["start"] : it["end"]], it["raw"])
