# UI TextMap

[![CI](https://github.com/ken2521t/ui-textmap/actions/workflows/ci.yml/badge.svg)](https://github.com/ken2521t/ui-textmap/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Source-Available](https://img.shields.io/badge/license-Source--Available-orange.svg)](LICENSE)

**Map every user-interface text occurrence across live apps, web pages, and multi-language source code into clean, translation-ready UTF-8 JSON.**

UI TextMap captures every visible label, button, placeholder, dialog, and widget string alongside its screen or source location, role, ancestor context, layout bounds, dynamic placeholders, and Unicode grapheme clusters (`\X` — preserving Arabic diacritics/tashkeel and ZWJ emoji). Two controls with identical captions (such as a navigation link and a submit button both labeled «حفظ») are recorded as distinct entries so localization pipelines, translators, and UI audits never lose context.

> شوف كلمة «حفظ» في [صفحة المثال](examples/settings.html) وظهوريها المنفصلين في [خريطة النصوص](examples/settings.map.json) — أول ظهور رابط داخل القائمة الرئيسية، والثاني زر في شاشة الإعدادات — أو جرّب مسح شاشة Flutter مباشرة عبر [مثال Dart](examples/settings_screen.dart).

---

## Why UI TextMap? (Ready for Localization & Project Organization)

- **Translation-Ready Output:** Export clean `--mode ui` maps free of imports, comments, debug logs, routes, and asset paths. Dynamic placeholders (`$user`, `${expr}`, `{{ expr }}`, `\(expr)`, `%1$s`, `{expr}`) are recorded with exact spans so automated translators or LLMs never corrupt runtime variables.
- **Round-Trip Source Patching & UI Audits:** Every source entry includes `file`, `line`, `column`, `start_offset`, `end_offset`, `role`, and `context`, making it straightforward to patch translated strings back into source files or audit hardcoded UI copy vs i18n keys across an entire repository.
- **Unicode & Arabic-First Precision:** Built on `\X` grapheme clusters (`regex`) rather than naive character splitting — Arabic letters with tashkeel (such as `حِ` + `فْ` + `ظ`) and multi-codepoint emoji (`🧑‍💻`) stay intact, with exact code-point offsets and CSS glyph rectangles in web captures.
- **Zero Heavy Parser Dependencies:** Static scanning across 10 languages runs in pure Python with no C compilers or external AST binaries required.

---

## Visual Results & Workflow

### 1. From Live Screens & Source Code to Translation-Ready Maps

![UI TextMap localization and project organization pipeline](docs/images/localization-workflow.svg)

### 2. Live Web Capture (`examples/settings.html` → JSON TextMap)

![Web capture preview showing RTL DOM bounds, Arabic grapheme clusters, and mapped JSON](docs/images/web-capture-preview.svg)

### 3. Multi-Language Static Source Scanning (`examples/settings_screen.dart` → Source Map)

![Static source scanning across 10 languages and real Dart output JSON](docs/images/multilang-source-preview.svg)

---

## How It Works

UI TextMap normalizes both **live runtime UI trees** and **static source AST/token streams** into one unified `schema_version = 1` UTF-8 JSON format:

1. **Extract:** Choose a runtime reader (`web`, `windows`, `mobile`) or static scanner (`source`) via CLI or Python API.
2. **Disambiguate & Filter:** Keep duplicate captions separate by recording full `path`, `role`, `context`, and `identifier` (or `named_arg`). In `--mode ui`, static scanners skip comments, imports/exports, logs (`print`/`debugPrint`/`console.*`/`Log.*`), URLs, routes, and asset paths.
3. **Protect Placeholders & Clusters:** Detect interpolation/format placeholders (`interpolations`) and split every string into Unicode `\X` `characters` with code-point `start`/`end` slices.
4. **Atomic UTF-8 Export:** Write maps atomically with `write_map` (`ensure_ascii=False`), automatically creating missing parent folders.

---

## Supported Platforms & Languages

### Runtime Screen Readers

| Target | Command / API | Dependencies | Coordinates & Geometry |
| --- | --- | --- | --- |
| **Web (DOM & Shadow Roots)** | `ui-textmap web` / `scan_web`, `scan_page` | `.[web]` (`playwright`) | Main-viewport CSS pixels + per-grapheme `rects` |
| **Windows Desktop (UIA)** | `ui-textmap windows` / `scan_window` | `.[windows]` (`pywinauto`) | Desktop screen pixels (`bounds`) |
| **Android (UiAutomator2)** | `ui-textmap mobile --platform android` / `scan_mobile` | Base (XML) or `.[mobile]` (`Appium`) | Android screen pixels (`bounds`) |
| **iOS (XCUITest)** | `ui-textmap mobile --platform ios` / `scan_mobile` | Base (XML) or `.[mobile]` (`Appium`) | iOS screen points (`bounds`) |

### Static Source Code Languages (`ui-textmap source` — Base Install)

| Language | Extensions | UI & Interpolation Coverage (`--mode ui`) |
| --- | --- | --- |
| **Dart / Flutter** | `.dart` | Flutter widgets (`Text`, `SelectableText`, `TextSpan`, `Tooltip`), named UI args & camelCase suffixes, `$name` / `${expr}` |
| **JavaScript / JSX** | `.js`, `.jsx` | JSX element text, UI attributes (`placeholder`, `title`, `alt`, `aria-label`, `label`, button `value`), template literals `` `${expr}` `` |
| **TypeScript / TSX** | `.ts`, `.tsx` | TSX element text, UI props/objects, template literals `` `${expr}` `` (ignores type generics, imports, `console.*`) |
| **HTML** | `.html`, `.htm` | Visible text nodes, UI attributes (`placeholder`, `alt`, `title`, `aria-label`, button `value`), inline `<script>` |
| **Vue** | `.vue` | Template text & attributes, `{{ expr }}` interpolation, `<script>` / `<script lang="ts">` with original file offsets |
| **Svelte** | `.svelte` | Markup text & UI attributes, `{expr}` interpolation (skips `{#if}`/`{:else}` control tags), `<script>` offsets |
| **Android XML** | `.xml` | Layout attributes (`android:text`, `android:hint`, `app:title`), `strings.xml` (`<string>`, `<item>`), `%s` / `%1$s` |
| **Kotlin** | `.kt` | Jetpack Compose & Android Views (`Text`, `setText`, `setHint`, named args), `$name` / `${expr}` |
| **Swift** | `.swift` | SwiftUI & UIKit (`Text`, `Button`, `Label`, `.navigationTitle`, `.text =`), `\(expr)` & extended `#"..."#` |
| **Python** | `.py` | PyQt/PySide/Tkinter/Streamlit UI calls & keyword args (`QLabel`, `setText`, `text=`, `label=`), f-strings `{expr}` |

---

## Installation

Requires **Python 3.10 or later**. Install from this repository checkout (or from PyPI once published):

```sh
# Local checkout (base package: multi-language static source scanning + mobile XML dumps)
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

Run via `ui-textmap` or `python -m ui_textmap` (verify installed version with `ui-textmap --version`).

---

## Quick Start & Examples

### Static Source Code (Multi-Language)

```powershell
# List all supported source languages and extensions
ui-textmap source --list-languages

# Scan a single Dart/Flutter screen (default --mode ui extracts UI strings only)
ui-textmap source examples/settings_screen.dart -o settings_dart.json

# Scan an entire multi-language project, filter by glob, or focus on one language
ui-textmap source src/ --exclude "*_test.*" -o ui_strings.json
ui-textmap source src/ --lang ts -o ts_strings.json
ui-textmap source lib/ --only "screens/*.dart" --mode all -o all_strings.json
```

In Python:

```python
from ui_textmap import scan_source, scan_source_file, write_map

single = scan_source_file("examples/settings_screen.dart")
project = scan_source("src/", mode="ui", exclude="*_test.*", lang="vue")
write_map(project, "out/source_map.json")
```

When scanning directories, common build/dependency folders (`node_modules`, `.next`, `dist`, `build`, `.venv`, `__pycache__`, `.dart_tool`, `.gradle`, `Pods`, `DerivedData`, `target`, `.git`) and generated files (`*.g.dart`, `*.freezed.dart`, `*.min.js`, `*.d.ts`) are skipped automatically unless you pass a specific file path directly.

### Live Web Capture

```sh
python -m pip install ".[web]"
python -m playwright install chromium
ui-textmap web examples/settings.html --wait-for "#settings" -o settings.json
python -m ui_textmap web examples/settings.html -o settings.json
```

To use an installed Chrome or Edge explicitly, pass `--channel chrome` or `--channel msedge`; if Playwright's default Chromium is not installed, `ui-textmap web` automatically tries installed Chrome and then Edge before asking you to run `playwright install chromium`. In Python, use `scan_page(page)` on an existing synchronous Playwright session.

### Windows Desktop

```powershell
ui-textmap windows --title "Notepad" -o window.json
Get-Process | Where-Object MainWindowHandle | Select-Object ProcessName, MainWindowTitle, MainWindowHandle
ui-textmap windows --handle 123456 -o window.json
```

The reader collects visible UI Automation element names, roles, automation IDs, and desktop rectangles, skipping password controls and guarding against transient UIA `COMError` nodes.

### Android and iOS

```python
from ui_textmap import scan_mobile, write_map

# driver is your connected Appium WebDriver.
write_map(scan_mobile(driver, screen="Settings"), "settings.json")
```

Or parse a saved Appium page source XML using the base package alone:

```sh
ui-textmap mobile screen.xml --platform android --screen Settings -o settings.json
```

Use `--platform ios` for XCUITest. Secure fields marked by the platform are skipped.

---

## Reading a Map (JSON Schema v1)

Sample entry from [examples/settings_screen.dart](examples/settings_screen.dart):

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

| Field | Meaning |
| --- | --- |
| `schema_version` | Map format version (currently `1`) |
| `environment` | Source of capture (`"web"`, `"windows"`, `"android"`, `"ios"`, or `"source"`) |
| `screen`, `coordinate_space` | Snapshot identity and coordinate system (`main-viewport-css-pixels`, `desktop-screen-pixels`, `android-screen-pixels`, `ios-screen-points`, or `source-code-offsets`) |
| `entries[].path` | Occurrence location in this screen tree or source location (`file:line:column`) |
| `role`, `context`, `identifier` | Element type or widget name, ancestor context, and optional identifier or named argument |
| `text`, `origin`, `language` | Original text run, native field or source literal kind, and source language (in `source` snapshots) |
| `bounds` | Containing element rectangle, when supplied |
| `file`, `line`, `column`, `start_offset`, `end_offset` | Source file path, 1-based line/column, and 0-based character slice offsets (present in `source` snapshots) |
| `has_interpolation`, `interpolations` | Whether a source string contains placeholders (`$name`, `${expr}`, `{{ expr }}`, `\(expr)`, `%1$s`, `{expr}`) and their exact spans inside `text` |
| `characters[].text` | One Unicode grapheme cluster (`\X`), e.g. an Arabic letter together with its vowel marks |
| `start`, `end` | Zero-based Unicode code point offsets in `text`, with an exclusive end; usable as Python slice indices |
| `rects` | Layout rectangles for that cluster; `null` when unavailable, or an empty list when the browser supplies no positive-area rectangle |

<details>
<summary>Coverage notes for runtime DOM and native accessibility readers</summary>

- The web reader measures DOM text ranges in CSS pixels relative to the captured main viewport. Rendered content below the fold is included, and open shadow roots, selected option captions, button values, and visible placeholders are captured. Nested frames, generated CSS content, and text painted onto a `<canvas>` are outside the web reader's coverage.
- Native coordinates refer to the control (Windows and Android screen pixels, iOS screen points). Mobile framework coverage (including React Native and Flutter) via `scan_mobile` depends on elements exposed to the native accessibility tree; for source-level extraction without running the app, use `ui-textmap source`.

</details>

---

## Verification

```sh
python -m unittest discover -s tests -v
```

- Tests run automatically in GitHub Actions across `ubuntu-latest` and `windows-latest` on Python `3.10` and `3.12` (see [.github/workflows/ci.yml](.github/workflows/ci.yml)).
- Set `TEXTMAP_BROWSER_CHANNEL=msedge` or `chrome` to run the browser integration tests against an installed browser locally.

## License

**UI TextMap Source-Available Non-Commercial License** — Copyright (c) 2026 **Ke**. All rights reserved.

- **Permitted:** Viewing the source code, installing, and using the software strictly for personal, educational, or non-commercial purposes.
- **Restricted:** Commercial use, modification or derivative works, and redistribution or republication are prohibited without prior written permission from **Ke**.

See [LICENSE](LICENSE) for the full license terms and commercial or custom licensing inquiries.

## Author

Developed and maintained by **Ke** — [github.com/ken2521t](https://github.com/ken2521t).
