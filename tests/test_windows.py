import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ui_textmap.windows import COMError, scan_window


def _uia_node(
    name,
    control_type,
    *,
    visible=True,
    password=False,
    bounds=(0, 0, 100, 40),
    automation_id="",
    children=(),
):
    left, top, right, bottom = bounds
    rect = SimpleNamespace(
        left=left,
        top=top,
        width=lambda: right - left,
        height=lambda: bottom - top,
    )
    return SimpleNamespace(
        name=name,
        control_type=control_type,
        visible=visible,
        element=SimpleNamespace(CurrentIsPassword=password),
        rectangle=rect,
        automation_id=automation_id,
        children=lambda: list(children),
    )


def _fake_window(handle, root_info):
    return SimpleNamespace(
        handle=handle,
        element_info=root_info,
        window_text=lambda: root_info.name,
    )


class WindowsMapTests(unittest.TestCase):
    def test_requires_windows_platform(self):
        with patch.object(sys, "platform", "linux"):
            with self.assertRaises(RuntimeError):
                scan_window(1234)

    def test_requires_either_handle_or_title(self):
        with patch.object(sys, "platform", "win32"):
            with self.assertRaises(ValueError):
                scan_window()
            with self.assertRaises(ValueError):
                scan_window(1234, title="Settings")

    def test_scan_window_collects_visible_text_skips_passwords_and_tracks_context(self):
        root_info = _uia_node(
            "الإعدادات",
            "Window",
            bounds=(10, 20, 410, 320),
            children=[
                _uia_node(
                    "القائمة",
                    "Menu",
                    children=[
                        _uia_node(
                            "حِفظ",
                            "MenuItem",
                            bounds=(20, 50, 100, 80),
                            automation_id="menu_save",
                        ),
                    ],
                ),
                _uia_node(
                    "حِفظ",
                    "Button",
                    bounds=(200, 240, 290, 280),
                    automation_id="btn_save",
                ),
                _uia_node("secret", "Edit", password=True, bounds=(20, 100, 200, 130)),
                _uia_node("hidden", "Text", visible=False, bounds=(20, 140, 100, 160)),
                _uia_node("   ", "Pane", bounds=(0, 0, 50, 50)),
            ],
        )

        class FakeDesktop:
            def __init__(self, backend=None):
                self.backend = backend

            def window(self, handle=None):
                self.requested_handle = handle
                return SimpleNamespace(wrapper_object=lambda: SimpleNamespace(element_info=root_info))

        fake_pywinauto = SimpleNamespace(Desktop=FakeDesktop)
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"pywinauto": fake_pywinauto}):
            result = scan_window(0x1234)

        self.assertEqual(result["environment"], "windows")
        self.assertEqual(result["coordinate_space"], "desktop-screen-pixels")
        self.assertEqual(result["screen"], {"title": "الإعدادات", "handle": 0x1234})

        entries = result["entries"]
        self.assertEqual([e["text"] for e in entries], ["الإعدادات", "القائمة", "حِفظ", "حِفظ"])
        _, _, menu_save, btn_save = entries
        self.assertNotEqual(menu_save["path"], btn_save["path"])
        self.assertEqual(menu_save["context"], ["الإعدادات", "القائمة"])
        self.assertEqual(btn_save["context"], ["الإعدادات"])
        self.assertEqual(btn_save["identifier"], "btn_save")
        self.assertEqual(btn_save["bounds"], {"x": 200, "y": 240, "width": 90, "height": 40})
        self.assertEqual(btn_save["characters"][0], {"text": "حِ", "start": 0, "end": 2, "rects": None})

    def test_scan_window_by_title_prefers_exact_match_and_supports_substring(self):
        exact_root = _uia_node("Notepad", "Window", children=[_uia_node("حفظ", "Button")])
        other_root = _uia_node("Notepad++", "Window", children=[_uia_node("Save", "Button")])
        notes_root = _uia_node("notes.txt - Editor", "Window", children=[_uia_node("OK", "Button")])

        class FakeDesktop:
            def __init__(self, backend=None):
                self.backend = backend

            def windows(self, visible_only=False):
                assert visible_only is True
                return [
                    _fake_window(101, other_root),
                    _fake_window(102, exact_root),
                    _fake_window(103, notes_root),
                ]

        fake_pywinauto = SimpleNamespace(Desktop=FakeDesktop)
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"pywinauto": fake_pywinauto}):
            exact_result = scan_window(title="notepad")
            sub_result = scan_window(title="notes.txt")

        self.assertEqual(exact_result["screen"], {"title": "Notepad", "handle": 102})
        self.assertEqual([e["text"] for e in exact_result["entries"]], ["Notepad", "حفظ"])
        self.assertEqual(sub_result["screen"], {"title": "notes.txt - Editor", "handle": 103})

    def test_scan_window_by_title_errors_when_missing_or_ambiguous(self):
        w1 = _fake_window(201, _uia_node("App - One", "Window"))
        w2 = _fake_window(202, _uia_node("App - Two", "Window"))

        class FakeDesktop:
            def __init__(self, backend=None):
                pass

            def windows(self, visible_only=False):
                return [w1, w2]

        fake_pywinauto = SimpleNamespace(Desktop=FakeDesktop)
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"pywinauto": fake_pywinauto}):
            with self.assertRaises(ValueError):
                scan_window(title="   ")
            with self.assertRaises(LookupError):
                scan_window(title="NonExistent")
            with self.assertRaises(ValueError) as ctx:
                scan_window(title="App")
        self.assertIn("201", str(ctx.exception))
        self.assertIn("202", str(ctx.exception))

    def test_scan_window_skips_transient_com_errors_and_strips_context_names(self):
        class BrokenVisibleNode:
            @property
            def visible(self):
                raise COMError(-2147220991, "element gone", (None, None, None, 0, None))

        class BrokenPasswordNode:
            visible = True

            @property
            def element(self):
                raise AttributeError("stale element")

        class BrokenChildrenNode:
            name = "  القسم  "
            control_type = "Group"
            visible = True
            element = SimpleNamespace(CurrentIsPassword=False)
            rectangle = SimpleNamespace(left=0, top=0, width=lambda: 50, height=lambda: 20)
            automation_id = "grp"

            def children(self):
                raise COMError(-2147220991, "children vanished", (None, None, None, 0, None))

        root_info = _uia_node(
            "  الإعدادات  ",
            "Window",
            children=[
                BrokenVisibleNode(),
                BrokenPasswordNode(),
                BrokenChildrenNode(),
                _uia_node("   ", "Pane", children=[_uia_node("حفظ", "Button")]),
            ],
        )

        class FakeDesktop:
            def __init__(self, backend=None):
                pass

            def window(self, handle=None):
                return SimpleNamespace(wrapper_object=lambda: SimpleNamespace(element_info=root_info))

        fake_pywinauto = SimpleNamespace(Desktop=FakeDesktop)
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"pywinauto": fake_pywinauto}):
            result = scan_window(0x99)

        self.assertEqual([e["text"] for e in result["entries"]], ["  الإعدادات  ", "  القسم  ", "حفظ"])
        self.assertEqual(result["entries"][1]["context"], ["الإعدادات"])
        self.assertEqual(result["entries"][2]["context"], ["الإعدادات"])
