import re
from xml.etree import ElementTree

from .mapping import native_entry, snapshot


def _bounds(attrs):
    android = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", attrs.get("bounds", ""))
    if android:
        left, top, right, bottom = map(int, android.groups())
        return dict(x=left, y=top, width=right-left, height=bottom-top)
    if all(key in attrs for key in ("x", "y", "width", "height")):
        return {key: float(attrs[key]) for key in ("x", "y", "width", "height")}
    return None


def scan_mobile_xml(xml, *, platform, screen=None):
    """Map a native UiAutomator2 or XCUITest hierarchy captured on one screen."""
    platform = platform.lower()
    if platform not in {"android", "ios"}:
        raise ValueError("platform must be android or ios")
    entries = []

    def visit(node, path, context):
        attrs = node.attrib
        role = attrs.get("class") or attrs.get("type") or node.tag
        if (attrs.get("displayed") == "false" or attrs.get("visible") == "false"
                or attrs.get("password") == "true" or "SecureTextField" in role):
            return
        fields = ("text", "content-desc") if platform == "android" else ("label", "value")
        seen = set()
        for field in fields:
            value = attrs.get(field, "")
            if not value.strip() or value in seen:
                continue
            seen.add(value)
            identifier = attrs.get("resource-id") or attrs.get("name") or None
            entries.append(native_entry(value, role, path, _bounds(attrs), field, context, identifier))
        for index, child in enumerate(node):
            visit(child, f"{path}/{index}", [*context, role])

    visit(ElementTree.fromstring(xml), "0", [])
    coordinates = "android-screen-pixels" if platform == "android" else "ios-screen-points"
    return snapshot(platform, {"name": screen}, coordinates, entries)


def scan_mobile(driver, *, screen=None):
    """Capture the current native screen of a caller-owned Appium session."""
    capabilities = getattr(driver, "capabilities", None) or {}
    platform = capabilities.get("platformName")
    if not isinstance(platform, str) or not platform.strip():
        raise ValueError(
            "Appium driver capabilities must include 'platformName' ('android' or 'ios')."
        )
    return scan_mobile_xml(driver.page_source, platform=platform, screen=screen)
