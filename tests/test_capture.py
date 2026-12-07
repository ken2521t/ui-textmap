import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

from ui_textmap import scan_mobile, scan_mobile_xml, scan_page, scan_web
from ui_textmap.web import _launch_browser


class MobileMapTests(unittest.TestCase):
    def test_android_duplicate_captions_bounds_and_protected_fields(self):
        xml = """<hierarchy><node class="Menu">
          <node class="Button" resource-id="save" text="حِفظ" bounds="[10,20][90,60]"/>
          <node class="TextView" text="حِفظ" bounds="[0,0][60,30]"/>
          <node password="true" text="private"/><node displayed="false" text="hidden"/>
        </node></hierarchy>"""
        driver = SimpleNamespace(page_source=xml, capabilities={"platformName": "Android"})
        result = scan_mobile(driver, screen="الإعدادات")
        button, label = result["entries"]
        self.assertNotEqual(button["path"], label["path"])
        self.assertEqual(button["identifier"], "save")
        self.assertEqual(button["bounds"], dict(x=10, y=20, width=80, height=40))
        self.assertEqual(button["characters"][0],
                         dict(text="حِ", start=0, end=2, rects=None))
        self.assertEqual(result["screen"]["name"], "الإعدادات")

    def test_ios_label_and_value(self):
        xml = """<AppiumAUT><XCUIElementTypeStaticText label="🧑‍💻" value="🧑‍💻"
          x="1" y="2" width="9" height="10" visible="true"/>
          <XCUIElementTypeSecureTextField value="private"/></AppiumAUT>"""
        result = scan_mobile_xml(xml, platform="ios")
        entry, = result["entries"]
        self.assertEqual(entry["characters"][0]["end"], 3)
        self.assertEqual(result["coordinate_space"], "ios-screen-points")
        self.assertEqual(entry["bounds"]["width"], 9)

    def test_scan_mobile_requires_platform_name_capability(self):
        with self.assertRaises(ValueError) as ctx:
            scan_mobile(SimpleNamespace(page_source="<hierarchy/>", capabilities={}))
        self.assertIn("platformName", str(ctx.exception))
        with self.assertRaises(ValueError):
            scan_mobile(SimpleNamespace(page_source="<hierarchy/>", capabilities={"platformName": ""}))


@unittest.skipUnless(find_spec("playwright"), "Install the web extra to run the browser test")
class WebMapTests(unittest.TestCase):
    def test_rendered_occurrences_and_ranges(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = _launch_browser(
                playwright,
                channel=os.getenv("TEXTMAP_BROWSER_CHANNEL") or None,
            )
            page = browser.new_page()
            page.set_content("""<title>Settings</title><main dir="rtl">
              <nav aria-label="Menu"><a href="#">حِفظ</a></nav>
              <button role=""><span>حِفظ</span></button>
              <span hidden>invisible</span><input placeholder="hint">
              <input type="password" value="secret" placeholder="password-hint">
              <div id="shadow"></div></main>""")
            page.locator("#shadow").evaluate("""el => {
                el.attachShadow({mode: 'open'}).innerHTML = '<button>🧑‍💻</button>';
            }""")
            result = scan_page(page)
            browser.close()
        entries = result["entries"]
        self.assertEqual([entry["text"] for entry in entries], ["حِفظ", "حِفظ", "hint", "🧑‍💻"])
        link, button, placeholder, shadow = entries
        self.assertNotEqual(link["path"], button["path"])
        self.assertIn("Menu", link["context"])
        self.assertEqual((link["role"], button["role"]), ("link", "button"))
        self.assertEqual(button["characters"][0]["text"], "حِ")
        self.assertGreater(button["characters"][0]["rects"][0]["width"], 0)
        self.assertIsNone(placeholder["characters"][0]["rects"])
        self.assertEqual(shadow["characters"][0]["end"], 3)

    def test_scan_web_captures_example_html(self):
        example = Path(__file__).resolve().parent.parent / "examples" / "settings.html"
        result = scan_web(
            example,
            wait_for="#settings",
            channel=os.getenv("TEXTMAP_BROWSER_CHANNEL") or None,
        )
        texts = [entry["text"] for entry in result["entries"]]
        self.assertEqual(texts.count("حفظ"), 2)
        self.assertIn("أدخل اسمك", texts)
