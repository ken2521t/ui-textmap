import unittest

from ui_textmap.sources.javascript import extract_javascript


class JavaScriptSourceTests(unittest.TestCase):
    def test_tsx_ui_vs_all_arabic_tashkeel_offsets_and_template_literals(self):
        code = """import React, { useState } from 'react';
export { Button } from './ui/button';
const cfg = require('./config.json');

// <span>داخل تعليق</span>
/* const x = 'تعليق متعدد'; */

type BoxProps<T> = { items: T[] };
const identity = <T,>(x: T): T => x;

export function SettingsCard({ userName, count }: { userName: string; count: number }) {
  const [status] = useState('pending');
  const re = /['"]test['"]/g;
  console.log('debug log', status, re);

  const meta = {
    emptyMessage: 'لا توجد عناصر حالياً',
    debugLabel: 'internal-box',
  };

  return (
    <section aria-label="قسم الإعدادات">
      <h1>إعْدَادَاتُ الحِسَابِ 🧑‍💻</h1>
      <p>{`مرحباً ${userName}، لديك ${count + 1} تنبيهات`}</p>
      <input type="text" placeholder="أدخل اسمك الكامل" value="raw-val" />
      <input type="submit" value="حِفْظ التغييرات" />
      <img src="/assets/logo.png" alt="شعار التطبيق" />
      <button title="تأكيد الحفظ" onClick={() => alert('تم الحفظ')}>
        {status === 'pending' ? 'قيد الانتظار' : 'مكتمل'}
      </button>
    </section>
  );
}
"""
        ui_entries = extract_javascript(code, file="SettingsCard.tsx", mode="ui", language="typescript", typescript=True)
        ui_texts = [e["text"] for e in ui_entries]
        self.assertEqual(
            ui_texts,
            [
                "لا توجد عناصر حالياً",
                "قسم الإعدادات",
                "إعْدَادَاتُ الحِسَابِ 🧑‍💻",
                "مرحباً ${userName}، لديك ${count + 1} تنبيهات",
                "أدخل اسمك الكامل",
                "حِفْظ التغييرات",
                "شعار التطبيق",
                "تأكيد الحفظ",
                "تم الحفظ",
                "قيد الانتظار",
                "مكتمل",
            ],
        )
        # Verify exact Arabic offset & grapheme clusters on JSX text.
        heading = next(e for e in ui_entries if e["text"].startswith("إعْدَادَاتُ"))
        self.assertEqual(heading["language"], "typescript")
        self.assertEqual(heading["role"], "h1")
        self.assertEqual(heading["origin"], "jsx-text")
        self.assertEqual(code[heading["start_offset"] : heading["end_offset"]], "إعْدَادَاتُ الحِسَابِ 🧑‍💻")
        self.assertEqual(heading["characters"][0]["text"], "إ")
        self.assertEqual(heading["characters"][-1]["text"], "🧑‍💻")

        # Verify template literal interpolation metadata.
        tpl = next(e for e in ui_entries if "تنبيهات" in e["text"])
        self.assertEqual(tpl["origin"], "js-template-literal")
        self.assertTrue(tpl["has_interpolation"])
        self.assertEqual(
            [(it["expression"], it["raw"]) for it in tpl["interpolations"]],
            [("userName", "${userName}"), ("count + 1", "${count + 1}")],
        )
        for it in tpl["interpolations"]:
            self.assertEqual(tpl["text"][it["start"] : it["end"]], it["raw"])

        # In `all` mode: imports/exports and comments stay excluded; console.log, require, state, etc. included.
        all_entries = extract_javascript(code, file="SettingsCard.tsx", mode="all", language="typescript", typescript=True)
        all_texts = [e["text"] for e in all_entries]
        self.assertIn("debug log", all_texts)
        self.assertIn("pending", all_texts)
        self.assertIn("./config.json", all_texts)
        self.assertIn("internal-box", all_texts)
        self.assertNotIn("react", all_texts)
        self.assertNotIn("./ui/button", all_texts)
        self.assertNotIn("داخل تعليق", all_texts)
        self.assertNotIn("تعليق متعدد", all_texts)

    def test_jsx_attribute_expression_and_escaped_dollar_template(self):
        code = r"""
export const Banner = ({ name }) => (
  <Tooltip title={`السعر \$50 لـ ${name}`}>
    <span>مرحباً</span>
  </Tooltip>
);
"""
        entries = extract_javascript(code, file="Banner.jsx", mode="ui", language="javascript")
        self.assertEqual(len(entries), 2)
        tip = entries[0]
        self.assertEqual(tip["text"], "السعر $50 لـ ${name}")
        self.assertEqual(tip["role"], "Tooltip")
        self.assertEqual(tip["identifier"], "title")
        self.assertTrue(tip["has_interpolation"])
        self.assertEqual(len(tip["interpolations"]), 1)
        self.assertEqual(tip["interpolations"][0]["expression"], "name")
        self.assertEqual(tip["text"][tip["interpolations"][0]["start"] : tip["interpolations"][0]["end"]], "${name}")

    def test_jsx_comments_and_inline_arabic_interpolation_offsets(self):
        code = (
            "export const Card = ({ name }) => (\n"
            "  <div>\n"
            "    {/* <span>تجاهل داخل تعليق JSX</span> */}\n"
            "    {/*\n"
            "      تعليق JSX متعدد الأسطر\n"
            "    */}\n"
            "    <span>العنوان: {`مرحباً ${name}!`}</span>\n"
            "  </div>\n"
            ");\n"
        )
        entries = extract_javascript(code, file="Card.jsx", mode="ui", language="javascript")
        self.assertEqual([e["text"] for e in entries], ["العنوان:", "مرحباً ${name}!"])
        tpl = entries[1]
        self.assertEqual(tpl["line"], 7)
        self.assertEqual(tpl["column"], 21)
        self.assertEqual(code[tpl["start_offset"] : tpl["end_offset"]], "`مرحباً ${name}!`")
        self.assertEqual(tpl["interpolations"], [{"raw": "${name}", "expression": "name", "kind": "expression", "start": 7, "end": 14}])
