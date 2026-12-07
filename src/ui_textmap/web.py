from importlib.resources import files
from pathlib import Path

from .mapping import snapshot

_FALLBACK_CHANNELS = ("chrome", "msedge")
_MISSING_BROWSER_MARKERS = (
    "executable doesn't exist",
    "executable does not exist",
    "is not found at",
    "playwright install",
)


def _is_missing_browser_error(error):
    message = str(error).lower()
    return any(marker in message for marker in _MISSING_BROWSER_MARKERS)


def _launch_browser(playwright, *, channel=None):
    """Launch Chromium, falling back to installed Chrome or Edge when unpinned."""
    from playwright.sync_api import Error as PlaywrightError

    if channel is not None:
        try:
            return playwright.chromium.launch(channel=channel)
        except PlaywrightError as error:
            if _is_missing_browser_error(error):
                raise RuntimeError(
                    f"Browser channel '{channel}' is not available. Run "
                    "'python -m playwright install chromium' or choose a different '--channel'."
                ) from error
            raise

    try:
        return playwright.chromium.launch(channel=None)
    except PlaywrightError as error:
        if not _is_missing_browser_error(error):
            raise
        initial_error = error

    for fallback in _FALLBACK_CHANNELS:
        try:
            return playwright.chromium.launch(channel=fallback)
        except PlaywrightError as error:
            if not _is_missing_browser_error(error):
                raise

    raise RuntimeError(
        "Playwright's default Chromium browser is not installed, and neither "
        "Chrome nor Edge could be launched automatically. Run "
        "'python -m playwright install chromium' or pass '--channel chrome' / '--channel msedge'."
    ) from initial_error


def scan_page(page):
    """Capture the current main document of an existing sync Playwright page."""
    script = files(__package__).joinpath("capture.js").read_text(encoding="utf-8")
    data = page.evaluate(script)
    return snapshot("web", data["screen"], "main-viewport-css-pixels", data["entries"])


def scan_web(target, *, wait_for=None, channel=None):
    """Open a URL or local HTML file in Chromium and capture its current page."""
    from playwright.sync_api import sync_playwright

    target = str(target)
    if not target.lower().startswith(("https://", "http://", "file://")):
        target = Path(target).resolve(strict=True).as_uri()
    with sync_playwright() as playwright:
        browser = _launch_browser(playwright, channel=channel)
        try:
            page = browser.new_page()
            page.goto(target)
            if wait_for:
                page.locator(wait_for).first.wait_for(state="visible")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            return scan_page(page)
        finally:
            browser.close()
