"""Pure-Python HTML, Vue SFC, and Svelte static source text extractor."""
import html as html_lib
import re

from ..mapping import source_entry
from .common import (
    COMMON_IGNORED_UI_ARGS,
    DEFAULT_EXCLUDE_DIRS,
    is_non_ui_string_value,
    is_ui_named_arg,
    line_starts,
    offset_to_line_col,
    validate_mode,
)
from .javascript import extract_javascript

_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}

_UI_ATTRS = {
    "placeholder",
    "title",
    "alt",
    "aria-label",
    "aria-placeholder",
    "label",
}

_IGNORED_MARKUP_ATTRS = COMMON_IGNORED_UI_ARGS | {
    "class",
    "id",
    "name",
    "type",
    "href",
    "src",
    "lang",
    "rel",
    "role",
    "for",
    "style",
    "d",
    "viewBox",
    "xmlns",
    "charset",
    "content",
    "method",
    "action",
}

_SKIP_TEXT_PARENT_TAGS = {"style", "noscript"}


def _scan_braced_span(content: str, start: int) -> int:
    """Scan balanced `{ ... }` starting at start (ignoring quotes/comments)."""
    n = len(content)
    depth = 1
    i = start + 1
    while i < n and depth > 0:
        ch = content[i]
        if ch in ("'", '"', "`"):
            q = ch
            i += 1
            while i < n:
                if content[i] == "\\":
                    i += 2
                    continue
                if content[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return i


def _find_svelte_control_blocks(segment: str) -> list[tuple[int, int]]:
    """Return (start, end) spans of Svelte {#...}/{:...}/{/...}/{@...} tags inside segment."""
    spans: list[tuple[int, int]] = []
    i = 0
    n = len(segment)
    while i < n:
        if segment[i] == "{":
            if i + 1 < n and segment[i + 1] in ("#", ":", "/", "@"):
                end = _scan_braced_span(segment, i)
                spans.append((i, end))
                i = end
                continue
            end = _scan_braced_span(segment, i)
            i = end
            continue
        i += 1
    return spans


def _parse_interpolations(text: str, *, dialect: str) -> list[dict]:
    """Detect Vue `{{ expr }}` or Svelte `{expr}` interpolations inside text."""
    interps: list[dict] = []
    n = len(text)
    i = 0
    if dialect == "vue":
        while i < n:
            if text[i : i + 2] == "{{":
                close = text.find("}}", i + 2)
                if close != -1:
                    end = close + 2
                    raw = text[i:end]
                    expr = text[i + 2 : close].strip()
                    interps.append(
                        {"raw": raw, "expression": expr, "kind": "expression", "start": i, "end": end}
                    )
                    i = end
                    continue
            i += 1
    elif dialect == "svelte":
        while i < n:
            if text[i] == "{":
                if i + 1 < n and text[i + 1] in ("#", ":", "/", "@"):
                    i = _scan_braced_span(text, i)
                    continue
                end = _scan_braced_span(text, i)
                raw = text[i:end]
                expr = text[i + 1 : end - 1].strip() if end > i + 1 and text[end - 1] == "}" else text[i + 1 : end].strip()
                interps.append(
                    {"raw": raw, "expression": expr, "kind": "expression", "start": i, "end": end}
                )
                i = end
                continue
            i += 1
    return interps


def _split_svelte_text_runs(raw_seg: str, seg_offset: int) -> list[tuple[str, int, int]]:
    """Split a raw text segment around Svelte control blocks {#if}, {:else}, {/if}, {@html}."""
    blocks = _find_svelte_control_blocks(raw_seg)
    if not blocks:
        return [(raw_seg, seg_offset, seg_offset + len(raw_seg))]
    runs: list[tuple[str, int, int]] = []
    cursor = 0
    for b_start, b_end in blocks:
        if b_start > cursor:
            runs.append((raw_seg[cursor:b_start], seg_offset + cursor, seg_offset + b_start))
        cursor = b_end
    if cursor < len(raw_seg):
        runs.append((raw_seg[cursor:], seg_offset + cursor, seg_offset + len(raw_seg)))
    return runs


def _extract_quoted_js_literal(expr: str) -> str | None:
    stripped = expr.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ("'", '"'):
        inner = stripped[1:-1]
        if stripped[0] not in inner:
            return inner
    return None


def extract_markup(
    content: str,
    *,
    file: str = "<memory>",
    mode: str = "ui",
    language: str = "html",
) -> list[dict]:
    """Extract mapped text entries from HTML, Vue SFC, or Svelte files."""
    validate_mode(mode)
    starts = line_starts(content)
    n = len(content)
    entries: list[dict] = []
    tag_stack: list[str] = []
    i = 0

    def emit_text_chunk(raw_chunk: str, chunk_offset: int) -> None:
        if any(t in _SKIP_TEXT_PARENT_TAGS for t in tag_stack):
            return
        sub_runs = _split_svelte_text_runs(raw_chunk, chunk_offset) if language == "svelte" else [(raw_chunk, chunk_offset, chunk_offset + len(raw_chunk))]
        parent_role = tag_stack[-1] if tag_stack else "text"
        for sub_raw, sub_start, sub_end in sub_runs:
            stripped = sub_raw.strip()
            if not stripped:
                continue
            lead = len(sub_raw) - len(sub_raw.lstrip())
            trail = len(sub_raw) - len(sub_raw.rstrip())
            abs_start = sub_start + lead
            abs_end = sub_end - trail
            normalized = re.sub(r"[ \t]*\r?\n[ \t]*", " ", html_lib.unescape(stripped))
            if mode == "ui" and is_non_ui_string_value(normalized):
                continue
            interps = _parse_interpolations(normalized, dialect=language)
            line, col = offset_to_line_col(starts, abs_start)
            entries.append(
                source_entry(
                    normalized,
                    file=file,
                    line=line,
                    column=col,
                    start_offset=abs_start,
                    end_offset=abs_end,
                    role=parent_role,
                    origin=f"{language}-text",
                    context=list(tag_stack),
                    identifier=None,
                    interpolations=interps,
                    language=language,
                )
            )

    while i < n:
        if content[i : i + 4] == "<!--":
            close = content.find("-->", i + 4)
            i = close + 3 if close != -1 else n
            continue

        if content[i : i + 2] in ("<!", "<?"):
            close = content.find(">", i + 2)
            i = close + 1 if close != -1 else n
            continue

        if content[i] == "<":
            if i + 1 < n and content[i + 1] == "/":
                close = content.find(">", i + 2)
                if close == -1:
                    break
                close_name = content[i + 2 : close].strip().lower()
                if close_name in tag_stack:
                    while tag_stack and tag_stack[-1] != close_name:
                        tag_stack.pop()
                    if tag_stack:
                        tag_stack.pop()
                i = close + 1
                continue

            if i + 1 < n and content[i + 1].isalpha():
                j = i + 1
                while j < n and (content[j].isalnum() or content[j] in ("-", "_", ":")):
                    j += 1
                tag_name = content[i + 1 : j].lower()
                i = j
                attrs: dict[str, tuple[str, int, int]] = {}
                ordered_attrs: list[tuple[str, str, int, int]] = []
                self_closing = False

                while i < n:
                    if content[i].isspace():
                        i += 1
                        continue
                    if content[i : i + 2] == "/>":
                        self_closing = True
                        i += 2
                        break
                    if content[i] == ">":
                        i += 1
                        break

                    # Parse attribute name (supports Vue `:attr`, `@evt`, `v-bind:attr`, etc.)
                    a_start = i
                    while i < n and not content[i].isspace() and content[i] not in ("=", ">", "/"):
                        i += 1
                    attr_name = content[a_start:i]
                    if not attr_name:
                        i += 1
                        continue
                    while i < n and content[i].isspace():
                        i += 1

                    attr_val = ""
                    val_start = a_start
                    val_end = i
                    if i < n and content[i] == "=":
                        i += 1
                        while i < n and content[i].isspace():
                            i += 1
                        if i < n and content[i] in ("'", '"'):
                            q = content[i]
                            val_start = i
                            i += 1
                            while i < n and content[i] != q:
                                i += 1
                            if i < n and content[i] == q:
                                i += 1
                            val_end = i
                            attr_val = html_lib.unescape(content[val_start + 1 : val_end - 1])
                        elif i < n and content[i] == "{":
                            val_start = i
                            val_end = _scan_braced_span(content, i)
                            attr_val = content[val_start:val_end]
                            i = val_end
                        else:
                            val_start = i
                            while i < n and not content[i].isspace() and content[i] not in (">", "/"):
                                i += 1
                            val_end = i
                            attr_val = content[val_start:val_end]

                    attrs[attr_name] = (attr_val, val_start, val_end)
                    ordered_attrs.append((attr_name, attr_val, val_start, val_end))

                # Evaluate attributes if not inside <style> / <script>.
                if tag_name not in ("script", "style", "meta", "link"):
                    attr_context = [*tag_stack, tag_name]
                    input_type = attrs.get("type", ("", 0, 0))[0].lower()
                    for attr_name, attr_val, val_start, val_end in ordered_attrs:
                        if not attr_val:
                            continue
                        is_vue_bound = attr_name.startswith(":") or attr_name.startswith("v-bind:")
                        is_vue_directive = attr_name.startswith(("@", "v-")) and not is_vue_bound
                        is_svelte_expr = language == "svelte" and attr_val.startswith("{") and attr_val.endswith("}")

                        if mode == "ui":
                            if is_vue_directive or attr_name.startswith("on:"):
                                continue
                            clean_name = attr_name[7:] if attr_name.startswith("v-bind:") else (attr_name[1:] if is_vue_bound else attr_name)
                            is_button_val = clean_name == "value" and (
                                tag_name == "button"
                                or (tag_name == "input" and input_type in {"button", "submit", "reset"})
                            )
                            if not (is_ui_named_arg(clean_name, _UI_ATTRS, _IGNORED_MARKUP_ATTRS) or is_button_val):
                                continue
                            effective_val = attr_val
                            if is_vue_bound:
                                lit = _extract_quoted_js_literal(attr_val)
                                if lit is None:
                                    continue
                                effective_val = lit
                            elif is_svelte_expr:
                                lit = _extract_quoted_js_literal(attr_val[1:-1])
                                if lit is None:
                                    continue
                                effective_val = lit
                            if is_non_ui_string_value(effective_val):
                                continue
                            line, col = offset_to_line_col(starts, val_start)
                            entries.append(
                                source_entry(
                                    effective_val,
                                    file=file,
                                    line=line,
                                    column=col,
                                    start_offset=val_start,
                                    end_offset=val_end,
                                    role=tag_name,
                                    origin=f"{language}-attribute",
                                    context=[*attr_context, clean_name],
                                    identifier=clean_name,
                                    interpolations=[],
                                    language=language,
                                )
                            )
                        else:
                            if is_non_ui_string_value(attr_val) and not attr_val.strip():
                                continue
                            line, col = offset_to_line_col(starts, val_start)
                            entries.append(
                                source_entry(
                                    attr_val,
                                    file=file,
                                    line=line,
                                    column=col,
                                    start_offset=val_start,
                                    end_offset=val_end,
                                    role=tag_name,
                                    origin=f"{language}-attribute",
                                    context=[*attr_context, attr_name],
                                    identifier=attr_name,
                                    interpolations=[],
                                    language=language,
                                )
                            )

                if tag_name in ("script", "style") and not self_closing:
                    close_tag = re.search(rf"</{tag_name}\s*>", content[i:], re.IGNORECASE)
                    body_end = i + close_tag.start() if close_tag else n
                    if tag_name == "script":
                        script_body = content[i:body_end]
                        lang_attr = attrs.get("lang", ("", 0, 0))[0].lower()
                        type_attr = attrs.get("type", ("", 0, 0))[0].lower()
                        is_ts = lang_attr in {"ts", "tsx"} or "typescript" in type_attr
                        js_entries = extract_javascript(
                            script_body,
                            file=file,
                            mode=mode,
                            language=language,
                            typescript=is_ts,
                        )
                        for entry in js_entries:
                            abs_start = i + entry["start_offset"]
                            abs_end = i + entry["end_offset"]
                            abs_line, abs_col = offset_to_line_col(starts, abs_start)
                            entry["start_offset"] = abs_start
                            entry["end_offset"] = abs_end
                            entry["line"] = abs_line
                            entry["column"] = abs_col
                            entry["path"] = f"{file}:{abs_line}:{abs_col}"
                            entry["context"] = [*tag_stack, "script", *entry["context"]]
                            entry["language"] = language
                            entries.append(entry)
                    i = i + close_tag.end() if close_tag else n
                    continue

                if not self_closing and tag_name not in _VOID_TAGS:
                    tag_stack.append(tag_name)
                continue

        # Text up to next '<'
        seg_start = i
        i += 1
        while i < n and content[i] != "<":
            if language == "svelte" and content[i] == "{":
                i = _scan_braced_span(content, i)
                continue
            i += 1
        emit_text_chunk(content[seg_start:i], seg_start)

    return entries


class HtmlExtractor:
    """Static source text extractor for HTML files."""

    language = "html"
    extensions = (".html", ".htm")
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ()

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_markup(content, file=file, mode=mode, language=self.language)


class VueExtractor:
    """Static source text extractor for Vue Single File Components (.vue)."""

    language = "vue"
    extensions = (".vue",)
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ()

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_markup(content, file=file, mode=mode, language=self.language)


class SvelteExtractor:
    """Static source text extractor for Svelte components (.svelte)."""

    language = "svelte"
    extensions = (".svelte",)
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ()

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_markup(content, file=file, mode=mode, language=self.language)
