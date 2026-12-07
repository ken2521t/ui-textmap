import sys

from .mapping import native_entry, snapshot


def _window_title(window):
    title = window.window_text()
    if title:
        return title
    return getattr(window.element_info, "name", None) or ""


def _window_handle(window):
    handle = getattr(window, "handle", None)
    if handle is None:
        handle = window.element_info.handle
    return int(handle)


def _find_window_by_title(desktop, title):
    needle = title.strip().casefold()
    if not needle:
        raise ValueError("Window title must not be empty.")

    candidates = []
    for window in desktop.windows(visible_only=True):
        text = _window_title(window).strip()
        if text:
            candidates.append((window, text))

    exact = [(window, text) for window, text in candidates if text.casefold() == needle]
    matches = exact or [(window, text) for window, text in candidates if needle in text.casefold()]
    if not matches:
        raise LookupError(f"No visible window found matching title {title!r}.")
    if len(matches) > 1:
        preview = ", ".join(f"{_window_handle(window)} ({text!r})" for window, text in matches[:5])
        raise ValueError(
            f"Multiple visible windows match title {title!r}: {preview}. "
            "Use a more specific --title or pass --handle."
        )
    return matches[0][0]


def scan_window(handle=None, *, title=None):
    """Inspect the UI Automation tree of one existing Windows window (HWND or title)."""
    if sys.platform != "win32":
        raise RuntimeError("The Windows reader requires Windows.")
    if (handle is None) == (title is None):
        raise ValueError("Provide either handle or title.")
    from pywinauto import Desktop

    desktop = Desktop(backend="uia")
    if handle is not None:
        resolved_handle = int(handle)
        root = desktop.window(handle=resolved_handle).wrapper_object().element_info
    else:
        window = _find_window_by_title(desktop, title)
        resolved_handle = _window_handle(window)
        root = window.element_info

    entries = []

    def visit(node, path, context):
        if not node.visible or node.element.CurrentIsPassword:
            return
        role = node.control_type
        name = node.name or ""
        if name.strip():
            box = node.rectangle
            bounds = dict(x=box.left, y=box.top, width=box.width(), height=box.height())
            entries.append(native_entry(name, role, path, bounds, "uia-name", context,
                                        node.automation_id or None))
        child_context = context
        if role in {"Window", "Pane", "MenuBar", "Menu", "MenuItem", "Group", "TabItem"} and name:
            child_context = [*context, name]
        for index, child in enumerate(node.children()):
            visit(child, f"{path}/{index}", child_context)

    visit(root, "0", [])
    return snapshot("windows", {"title": root.name, "handle": resolved_handle},
                    "desktop-screen-pixels", entries)
