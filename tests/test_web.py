from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from playwright.sync_api import Error as PlaywrightError

from ui_textmap.web import _launch_browser, scan_web


class WebLaunchTests(unittest.TestCase):
    def _mock_playwright(self, side_effects):
        playwright = MagicMock()
        playwright.chromium.launch.side_effect = side_effects
        return playwright

    def test_uses_default_chromium_when_available(self):
        browser = MagicMock()
        playwright = self._mock_playwright([browser])
        result = _launch_browser(playwright)
        self.assertIs(result, browser)
        playwright.chromium.launch.assert_called_once_with(channel=None)

    def test_falls_back_to_chrome_when_chromium_missing(self):
        browser = MagicMock()
        missing_chromium = PlaywrightError(
            "BrowserType.launch: Executable doesn't exist at /tmp/chromium\nRun playwright install"
        )
        playwright = self._mock_playwright([missing_chromium, browser])
        result = _launch_browser(playwright)
        self.assertIs(result, browser)
        self.assertEqual(
            [call.kwargs["channel"] for call in playwright.chromium.launch.call_args_list],
            [None, "chrome"],
        )

    def test_falls_back_to_msedge_when_chromium_and_chrome_missing(self):
        browser = MagicMock()
        missing_chromium = PlaywrightError("BrowserType.launch: Executable doesn't exist")
        missing_chrome = PlaywrightError(
            "BrowserType.launch: Chromium distribution 'chrome' is not found at /usr/bin/chrome"
        )
        playwright = self._mock_playwright([missing_chromium, missing_chrome, browser])
        result = _launch_browser(playwright)
        self.assertIs(result, browser)
        self.assertEqual(
            [call.kwargs["channel"] for call in playwright.chromium.launch.call_args_list],
            [None, "chrome", "msedge"],
        )

    def test_raises_helpful_error_when_no_browser_installed(self):
        missing_chromium = PlaywrightError("BrowserType.launch: Executable doesn't exist")
        missing_chrome = PlaywrightError("Chromium distribution 'chrome' is not found at ...")
        missing_edge = PlaywrightError("Chromium distribution 'msedge' is not found at ...")
        playwright = self._mock_playwright([missing_chromium, missing_chrome, missing_edge])
        with self.assertRaises(RuntimeError) as ctx:
            _launch_browser(playwright)
        msg = str(ctx.exception)
        self.assertIn("playwright install chromium", msg)
        self.assertIn("--channel", msg)

    def test_explicit_channel_missing_does_not_fallback(self):
        missing_chrome = PlaywrightError("Chromium distribution 'chrome' is not found at ...")
        playwright = self._mock_playwright([missing_chrome])
        with self.assertRaises(RuntimeError) as ctx:
            _launch_browser(playwright, channel="chrome")
        self.assertIn("chrome", str(ctx.exception))
        self.assertIn("--channel", str(ctx.exception))
        playwright.chromium.launch.assert_called_once_with(channel="chrome")

    def test_non_missing_error_does_not_fallback(self):
        boom = PlaywrightError("BrowserType.launch: Target page, context or browser has been closed")
        playwright = self._mock_playwright([boom])
        with self.assertRaises(PlaywrightError):
            _launch_browser(playwright)
        playwright.chromium.launch.assert_called_once_with(channel=None)

    def test_scan_web_resolves_local_file_waits_and_closes_browser(self):
        page = MagicMock()
        page.evaluate.side_effect = [
            True,
            {
                "screen": {"title": "Test", "url": "file:///page.html", "viewport": {}, "scroll": {}},
                "entries": [],
            },
        ]
        browser = MagicMock()
        browser.new_page.return_value = page
        playwright = self._mock_playwright([browser])
        ctx_manager = MagicMock()
        ctx_manager.__enter__.return_value = playwright
        ctx_manager.__exit__.return_value = False

        with TemporaryDirectory() as tmp:
            html = Path(tmp) / "index.html"
            html.write_text("<p>hi</p>", encoding="utf-8")
            with patch("playwright.sync_api.sync_playwright", return_value=ctx_manager):
                result = scan_web(html, wait_for="#app")

        page.goto.assert_called_once_with(html.resolve().as_uri())
        page.locator.assert_called_once_with("#app")
        page.locator.return_value.first.wait_for.assert_called_once_with(state="visible")
        browser.close.assert_called_once()
        self.assertEqual(result["environment"], "web")

    def test_scan_web_treats_url_schemes_case_insensitively(self):
        for target in ("HTTPS://example.com/app", "Http://localhost:8080", "FILE:///C:/temp/page.html"):
            page = MagicMock()
            page.evaluate.side_effect = [
                True,
                {"screen": {"title": "T", "url": target, "viewport": {}, "scroll": {}}, "entries": []},
            ]
            browser = MagicMock()
            browser.new_page.return_value = page
            playwright = self._mock_playwright([browser])
            ctx_manager = MagicMock()
            ctx_manager.__enter__.return_value = playwright
            ctx_manager.__exit__.return_value = False

            with patch("playwright.sync_api.sync_playwright", return_value=ctx_manager):
                scan_web(target)
            page.goto.assert_called_once_with(target)
