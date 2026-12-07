from importlib.resources import files
from pathlib import Path

from .mapping import snapshot


def scan_page(page):
    """Capture the current main document of an existing sync Playwright page."""
    script = files(__package__).joinpath("capture.js").read_text(encoding="utf-8")
    data = page.evaluate(script)
    return snapshot("web", data["screen"], "main-viewport-css-pixels", data["entries"])


def scan_web(target, *, wait_for=None, channel=None):
    """Open a URL or local HTML file in Chromium and capture its current page."""
    from playwright.sync_api import sync_playwright

    target = str(target)
    if not target.startswith(("https://", "http://", "file://")):
        target = Path(target).resolve(strict=True).as_uri()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        try:
            page = browser.new_page()
            page.goto(target)
            if wait_for:
                page.locator(wait_for).first.wait_for(state="visible")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            return scan_page(page)
        finally:
            browser.close()
