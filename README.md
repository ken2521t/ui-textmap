# UI TextMap

A Python library for mapping text in running applications and web pages. Each occurrence has a screen, element role, tree path, element bounds, and a sequence of Unicode grapheme clusters. Two controls with the same caption produce separate entries. Output is UTF-8 JSON and preserves Arabic text.

شوف كلمة «حفظ» في [صفحة المثال](examples/settings.html) وظهوريها في [خريطة النصوص](examples/settings.map.json). أول ظهور رابط داخل القائمة الرئيسية، والثاني زر في شاشة الإعدادات.

## Try a web capture

From this checkout, with Python 3.10 or later:

```sh
python -m pip install ".[web]"
python -m playwright install chromium
ui-textmap web examples/settings.html -o settings.json
```

To use an installed Chrome or Edge explicitly, pass `--channel chrome` or `--channel msedge`; if Playwright's default Chromium is not installed, `ui-textmap web` automatically tries installed Chrome and then Edge before asking you to run `playwright install chromium`. The example has two occurrences of «حفظ», one link inside a navigation menu and one button. To capture a dynamically loaded screen, pass `--wait-for "#settings"`. In Python, use `scan_page(page)` after navigating or opening a menu with an existing synchronous Playwright session.

## Windows desktop

Install with `python -m pip install ".[windows]"`. On Windows, capture a window directly by its title (or substring) with `--title`, or list open window handles in PowerShell and pass `--handle`:

```powershell
ui-textmap windows --title "Notepad" -o window.json
Get-Process | Where-Object MainWindowHandle | Select-Object ProcessName, MainWindowTitle, MainWindowHandle
ui-textmap windows --handle 123456 -o window.json
```

Replace 123456 with the chosen HWND. The reader collects visible UI Automation element names, roles, automation IDs and desktop rectangles. Group and child accessible names can repeat. An accessible name can describe an icon. Custom controls, minimized windows and menus hosted in a separate window can expose less text; capture a separate window by its own handle.

## Android and iOS

For an existing Appium **native context** session using UiAutomator2 or XCUITest, install `python -m pip install ".[mobile]"` and capture the screen after navigating to it:

```python
from ui_textmap import scan_mobile, write_map

# driver is your connected Appium WebDriver.
write_map(scan_mobile(driver, screen="Settings"), "settings.json")
```

Alternatively, install the base package with `python -m pip install .` and read a saved Appium page source with `ui-textmap mobile screen.xml --platform android --screen Settings -o settings.json`. Use `--platform ios` for XCUITest. Android uses text and content descriptions. iOS uses labels and values, preserving the field as the entry's origin. Secure controls marked by the platform are skipped. A snapshot can contain other personal content.

React, Vue and Angular pages are read through their rendered DOM. Mobile framework coverage, including React Native and Flutter, depends on the elements exposed to the native accessibility tree. For Flutter Web, the reader needs text exposed through the rendered DOM. Framework-specific rendering and custom drawing can limit coverage.

## Reading a map

| Field | Meaning |
| --- | --- |
| `screen`, `coordinate_space` | Snapshot identity and the coordinate system for all rectangles |
| `entries[].path` | Occurrence location in this screen tree; paths can change on the next render |
| `role`, `context`, `identifier` | Element type, ancestor context, and optional element identifier |
| `text`, `origin` | Original text run or exposed native field and its source |
| `bounds` | Containing element rectangle, when supplied |
| `characters[].text` | One grapheme cluster, e.g. an Arabic letter together with its vowel marks |
| `start`, `end` | Zero-based Unicode code point offsets in the occurrence, with an exclusive end; usable as Python slice indices |
| `rects` | Layout rectangles for that cluster; null when unavailable, an empty list when the browser supplies no positive-area rectangle |

The web reader measures DOM text ranges in CSS pixels relative to the captured main viewport. A character's layout box can overlap its neighbour in a ligature. Rendered content below the fold is included, so scrolling changes viewport coordinates. This is a layout snapshot and does not test occlusion. It reads main-document text nodes and open shadow roots plus selected option captions, explicit button values and visible input placeholders. Source spacing is retained inside text runs. Nested frames, generated CSS content, text painted onto a canvas, and source-file line numbers are outside this reader's coverage.

Native coordinates refer to the control (Windows and Android screen pixels, iOS screen points). Native character geometry is unavailable in these readers and is stored as null. Capture each screen or menu state you want to map.

## Verification

```sh
python -m unittest discover -s tests -v
```

The browser integration test uses the Playwright Chromium installation. Set `TEXTMAP_BROWSER_CHANNEL=msedge` or `chrome` to test an installed browser. The mobile tests use XML fixtures. Live device capture requires a configured Appium session.
