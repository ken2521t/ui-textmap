import sys

from .mapping import native_entry, snapshot


def scan_window(handle):
    """Inspect the UI Automation tree of one existing Windows window (HWND)."""
    if sys.platform != "win32":
        raise RuntimeError("The Windows reader requires Windows.")
    from pywinauto import Desktop

    root = Desktop(backend="uia").window(handle=int(handle)).wrapper_object().element_info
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
    return snapshot("windows", {"title": root.name, "handle": int(handle)},
                    "desktop-screen-pixels", entries)
