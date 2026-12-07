# UI TextMap

A Python library for mapping text in running applications, web pages, and static source files. Each occurrence has a screen or source location, element role, tree path or AST context, optional layout bounds, and a sequence of Unicode grapheme clusters. Two controls with the same caption produce separate entries. Output is UTF-8 JSON and preserves Arabic text.

شوف كلمة «حفظ» في [صفحة المثال](examples/settings.html) وظهوريها في [خريطة النصوص](examples/settings.map.json). أول ظهور رابط داخل القائمة الرئيسية، والثاني زر في شاشة الإعدادات.

## Installation

With Python 3.10 or later, install from this local checkout (development / before PyPI release) or from PyPI once published:

```sh
# Local checkout (base package: static Dart source scanning + mobile XML dumps)
python -m pip install .
python -m pip install ".[web]"       # Web capture (Playwright)
python -m pip install ".[windows]"   # Windows UI Automation (pywinauto)
python -m pip install ".[mobile]"    # Live Appium sessions

# From PyPI (once published)
python -m pip install ui-textmap
python -m pip install "ui-textmap[web]"
python -m pip install "ui-textmap[windows]"
python -m pip install "ui-textmap[mobile]"
```

Run the CLI as `ui-textmap` or `python -m ui_textmap` (check installed version with `ui-textmap --version`).

## Try a web capture

From a checkout with `[web]` installed:

```sh
python -m pip install ".[web]"
python -m playwright install chromium
ui-textmap web examples/settings.html -o settings.json
python -m ui_textmap web examples/settings.html -o settings.json
```

To use an installed Chrome or Edge explicitly, pass `--channel chrome` or `--channel msedge`; if Playwright's default Chromium is not installed, `ui-textmap web` automatically tries installed Chrome and then Edge before asking you to run `playwright install chromium`. The example has two occurrences of «حفظ», one link inside a navigation menu and one button. To capture a dynamically loaded screen, pass `--wait-for "#settings"`. In Python, use `scan_page(page)` after navigating or opening a menu with an existing synchronous Playwright session.

## Windows desktop

Install with `python -m pip install ".[windows]"` (or `"ui-textmap[windows]"` once published on PyPI). On Windows, capture a window directly by its title (or substring) with `--title`, or list open window handles in PowerShell and pass `--handle`:

```powershell
ui-textmap windows --title "Notepad" -o window.json
Get-Process | Where-Object MainWindowHandle | Select-Object ProcessName, MainWindowTitle, MainWindowHandle
ui-textmap windows --handle 123456 -o window.json
```

Replace 123456 with the chosen HWND. The reader collects visible UI Automation element names, roles, automation IDs and desktop rectangles. Group and child accessible names can repeat. An accessible name can describe an icon. Custom controls, minimized windows and menus hosted in a separate window can expose less text; capture a separate window by its own handle.

## Android and iOS

For an existing Appium **native context** session using UiAutomator2 or XCUITest, install `python -m pip install ".[mobile]"` (or `"ui-textmap[mobile]"` once published on PyPI) and capture the screen after navigating to it:

```python
from ui_textmap import scan_mobile, write_map

# driver is your connected Appium WebDriver.
write_map(scan_mobile(driver, screen="Settings"), "settings.json")
```

Alternatively, install the base package with `python -m pip install .` and read a saved Appium page source with `ui-textmap mobile screen.xml --platform android --screen Settings -o settings.json`. Use `--platform ios` for XCUITest. Android uses text and content descriptions. iOS uses labels and values, preserving the field as the entry's origin. Secure controls marked by the platform are skipped. A snapshot can contain other personal content.

React, Vue and Angular pages are read through their rendered DOM. Mobile framework coverage, including React Native and Flutter, depends on the elements exposed to the native accessibility tree. For Flutter Web, the reader needs text exposed through the rendered DOM. Framework-specific rendering and custom drawing can limit coverage.

## Static source code (Multi-language)

Scan UI text directly from source code across Web, Mobile, and Desktop stacks without running the app or installing heavy third-party parsers:

| Language | Extensions | UI & Interpolation Coverage (`--mode ui`) |
| --- | --- | --- |
| Dart / Flutter | `.dart` | Flutter widgets (`Text`, `SelectableText`, `TextSpan`, `Tooltip`), UI properties & camelCase suffixes, `$name` / `${expr}` |
| JavaScript / JSX | `.js`, `.jsx` | JSX element text, UI attributes (`placeholder`, `title`, `alt`, `aria-label`, `label`), template literals `` `${expr}` `` |
| TypeScript / TSX | `.ts`, `.tsx` | TSX element text, UI props/objects, template literals `` `${expr}` `` (ignores type generics, imports, `console.*`) |
| HTML | `.html`, `.htm` | Visible text nodes, UI attributes (`placeholder`, `alt`, `title`, `aria-label`, button `value`), inline `<script>` |
| Vue | `.vue` | Template text & attributes, `{{ expr }}` interpolation, `<script>` / `<script lang="ts">` with original file offsets |
| Svelte | `.svelte` | Markup text & UI attributes, `{expr}` interpolation (skips `{#if}`/`{:else}` control tags), `<script>` offsets |
| Android XML | `.xml` | Layout attributes (`android:text`, `android:hint`, `app:title`), `strings.xml` (`<string>`, `<item>`), `%s` / `%1$s` |
| Kotlin | `.kt` | Jetpack Compose & Android Views (`Text`, `setText`, `setHint`, named args), `$name` / `${expr}` |
| Swift | `.swift` | SwiftUI & UIKit (`Text`, `Button`, `Label`, `.navigationTitle`, `.text =`), `\(expr)` & extended `#"..."#` |
| Python | `.py` | PyQt/PySide/Tkinter/Streamlit UI calls & keyword args (`QLabel`, `setText`, `text=`, `label=`), f-strings `{expr}` |

```powershell
# List all supported source languages and extensions
ui-textmap source --list-languages

# Scan a single Dart file (default --mode ui extracts UI strings only)
ui-textmap source examples/settings_screen.dart -o settings_dart.json

# Scan a multi-language project directory, or filter to a single language
ui-textmap source src/ --exclude "*_test.*" -o ui_strings.json
ui-textmap source src/ --lang ts -o ts_strings.json
ui-textmap source lib/ --only "screens/*.dart" --mode all -o all_strings.json
```

In Python, use `scan_source` or `scan_source_file`:

```python
from ui_textmap import scan_source, scan_source_file, write_map

single = scan_source_file("examples/settings_screen.dart")
project = scan_source("src/", mode="ui", exclude="*_test.*", lang="vue")
write_map(project, "source_map.json")
```

When scanning directories, build/dependency folders (`node_modules`, `.next`, `dist`, `build`, `.venv`, `__pycache__`, `.dart_tool`, `.gradle`, `Pods`, `DerivedData`, `target`, `.git`) and generated files (`*.g.dart`, `*.freezed.dart`, `*.min.js`, `*.d.ts`) are skipped automatically unless you target a file path explicitly.

Sample entry from [the Dart example](examples/settings_screen.dart):

```json
{
  "text": "مرحباً $userName، لديك ${unreadCount} تنبيهات",
  "origin": "dart-string",
  "path": "examples/settings_screen.dart:23:16",
  "role": "Text",
  "context": ["SettingsScreen", "build", "Scaffold", "Column", "Text"],
  "identifier": null,
  "bounds": null,
  "file": "examples/settings_screen.dart",
  "line": 23,
  "column": 16,
  "start_offset": 565,
  "end_offset": 612,
  "has_interpolation": true,
  "interpolations": [
    {
      "raw": "$userName",
      "expression": "userName",
      "kind": "identifier",
      "start": 7,
      "end": 16
    },
    {
      "raw": "${unreadCount}",
      "expression": "unreadCount",
      "kind": "expression",
      "start": 23,
      "end": 37
    }
  ],
  "language": "dart"
}
```

## Reading a map

| Field | Meaning |
| --- | --- |
| `screen`, `coordinate_space` | Snapshot identity and the coordinate system for all rectangles or offsets |
| `entries[].path` | Occurrence location in this screen tree or source location (`file:line:column`) |
| `role`, `context`, `identifier` | Element type or widget name, ancestor context, and optional identifier or named argument |
| `text`, `origin`, `language` | Original text run, native field or source literal kind, and source language (in `source` snapshots) |
| `bounds` | Containing element rectangle, when supplied |
| `file`, `line`, `column`, `start_offset`, `end_offset` | Source file path, 1-based line/column, and 0-based character slice offsets (present in `source` snapshots) |
| `has_interpolation`, `interpolations` | Whether a source string contains placeholders (`$name`, `${expr}`, `{{ expr }}`, `\(expr)`, `%1$s`, etc.) and their exact spans inside `text` |
| `characters[].text` | One grapheme cluster, e.g. an Arabic letter together with its vowel marks |
| `start`, `end` | Zero-based Unicode code point offsets in the occurrence, with an exclusive end; usable as Python slice indices |
| `rects` | Layout rectangles for that cluster; null when unavailable, an empty list when the browser supplies no positive-area rectangle |

The web reader measures DOM text ranges in CSS pixels relative to the captured main viewport. A character's layout box can overlap its neighbour in a ligature. Rendered content below the fold is included, so scrolling changes viewport coordinates. This is a layout snapshot and does not test occlusion. It reads main-document text nodes and open shadow roots plus selected option captions, explicit button values and visible input placeholders. Source spacing is retained inside text runs. Nested frames, generated CSS content, and text painted onto a canvas are outside the web reader's coverage.

Native coordinates refer to the control (Windows and Android screen pixels, iOS screen points). Native character geometry is unavailable in these readers and is stored as null. Capture each screen or menu state you want to map.

## Verification

```sh
python -m unittest discover -s tests -v
```

The browser integration test uses the Playwright Chromium installation. Set `TEXTMAP_BROWSER_CHANNEL=msedge` or `chrome` to test an installed browser. The mobile tests use XML fixtures. Live device capture requires a configured Appium session.
