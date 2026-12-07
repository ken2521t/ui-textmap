"""Pure-Python Android XML (layouts & strings.xml) static source text extractor."""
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

_ANDROID_UI_LOCAL_ATTRS = {
    "text",
    "hint",
    "contentDescription",
    "title",
    "subtitle",
    "summary",
    "label",
    "prompt",
    "positiveButtonText",
    "negativeButtonText",
    "dialogTitle",
    "dialogMessage",
    "helperText",
    "error",
    "counterOverflowText",
    "placeholderText",
    "prefixText",
    "suffixText",
}

_IGNORED_XML_ATTRS = COMMON_IGNORED_UI_ARGS | {
    "id",
    "name",
    "style",
    "theme",
    "tag",
    "transitionName",
    "fontFamily",
    "layout_width",
    "layout_height",
    "inputType",
    "imeOptions",
    "onClick",
    "src",
    "srcCompat",
    "background",
}

_RESOURCE_REF_RE = re.compile(
    r"^(?:@[+*]?[A-Za-z0-9_.:-]+/[A-Za-z0-9_.:-]+|\?(?:[A-Za-z0-9_.:-]+:)?(?:attr/)?[A-Za-z0-9_.:-]+)$"
)
_ANDROID_FORMAT_RE = re.compile(
    r"(%%)|%((?:[1-9]\d*\$)?[-#+ 0,(]*\d*(?:\.\d+)?[bBhHsScCdoxXeEfgGaAtT])"
)


def _find_android_format_placeholders(text: str) -> list[dict]:
    """Detect printf-style Android format placeholders (%s, %1$s, %d, etc.)."""
    interps: list[dict] = []
    for m in _ANDROID_FORMAT_RE.finditer(text):
        if m.group(1) is not None:
            continue
        raw = m.group(0)
        interps.append(
            {
                "raw": raw,
                "expression": m.group(2),
                "kind": "format",
                "start": m.start(),
                "end": m.end(),
            }
        )
    return interps


def _is_android_reference(value: str) -> bool:
    return bool(_RESOURCE_REF_RE.match(value.strip()))


def extract_xml(content: str, *, file: str = "<memory>", mode: str = "ui") -> list[dict]:
    """Extract mapped text entries from Android layout or strings.xml content."""
    validate_mode(mode)
    starts = line_starts(content)
    n = len(content)
    entries: list[dict] = []
    stack: list[tuple[str, str | None]] = []  # (tag_name, name_attr)
    i = 0

    def emit_resource_text(raw_chunk: str, chunk_start: int, chunk_end: int) -> None:
        if not stack:
            return
        tag_name, item_name = stack[-1]
        is_resource_entry = tag_name == "string" or (
            tag_name == "item" and len(stack) >= 2 and stack[-2][0] in {"string-array", "plurals"}
        )
        if mode == "ui" and not is_resource_entry:
            return
        stripped = raw_chunk.strip()
        if not stripped:
            return
        lead = len(raw_chunk) - len(raw_chunk.lstrip())
        trail = len(raw_chunk) - len(raw_chunk.rstrip())
        abs_start = chunk_start + lead
        abs_end = chunk_end - trail
        text = html_lib.unescape(stripped)
        if mode == "ui":
            if _is_android_reference(text) or is_non_ui_string_value(text):
                return
        line, col = offset_to_line_col(starts, abs_start)
        identifier = item_name
        if identifier is None and tag_name == "item" and len(stack) >= 2:
            identifier = stack[-2][1]
        ctx = [t for t, _ in stack]
        if identifier and identifier not in ctx:
            ctx.append(identifier)
        entries.append(
            source_entry(
                text,
                file=file,
                line=line,
                column=col,
                start_offset=abs_start,
                end_offset=abs_end,
                role=tag_name,
                origin="android-xml-resource" if is_resource_entry else "xml-text",
                context=ctx,
                identifier=identifier,
                interpolations=_find_android_format_placeholders(text),
                language="xml",
            )
        )

    while i < n:
        if content[i : i + 4] == "<!--":
            close = content.find("-->", i + 4)
            i = close + 3 if close != -1 else n
            continue
        if content[i : i + 9] == "<![CDATA[":
            close = content.find("]]>", i + 9)
            end = close + 3 if close != -1 else n
            inner_end = close if close != -1 else n
            emit_resource_text(content[i + 9 : inner_end], i + 9, inner_end)
            i = end
            continue
        if content[i : i + 2] in ("<?", "<!"):
            close = content.find(">", i + 2)
            i = close + 1 if close != -1 else n
            continue

        if content[i] == "<":
            if i + 1 < n and content[i + 1] == "/":
                close = content.find(">", i + 2)
                if close == -1:
                    break
                close_name = content[i + 2 : close].strip()
                for idx in range(len(stack) - 1, -1, -1):
                    if stack[idx][0] == close_name:
                        del stack[idx:]
                        break
                i = close + 1
                continue

            if i + 1 < n and (content[i + 1].isalpha() or content[i + 1] == "_"):
                j = i + 1
                while j < n and (content[j].isalnum() or content[j] in ("-", "_", ".", ":")):
                    j += 1
                tag_name = content[i + 1 : j]
                i = j
                attrs: list[tuple[str, str, int, int]] = []
                attr_map: dict[str, str] = {}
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
                    attr_map[attr_name] = attr_val
                    attrs.append((attr_name, attr_val, val_start, val_end))

                short_tag = tag_name.split(".")[-1]
                tag_id = attr_map.get("android:id") or attr_map.get("name") or None
                tag_ctx = [*[t for t, _ in stack], short_tag]

                for attr_name, attr_val, val_start, val_end in attrs:
                    if not attr_val:
                        continue
                    if ":" in attr_name:
                        ns, local_attr = attr_name.split(":", 1)
                    else:
                        ns, local_attr = "", attr_name
                    if mode == "ui":
                        if ns in {"tools", "xmlns"} or attr_name.startswith("xmlns"):
                            continue
                        if ns not in {"android", "app", ""}:
                            continue
                        if ns == "" and local_attr not in _ANDROID_UI_LOCAL_ATTRS:
                            continue
                        if not is_ui_named_arg(local_attr, _ANDROID_UI_LOCAL_ATTRS, _IGNORED_XML_ATTRS):
                            continue
                        if _is_android_reference(attr_val) or is_non_ui_string_value(attr_val):
                            continue
                    else:
                        if not attr_val.strip():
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
                            role=short_tag,
                            origin="android-xml-attr" if mode == "ui" or ns in {"android", "app"} else "xml-attr",
                            context=[*tag_ctx, attr_name],
                            identifier=attr_name,
                            interpolations=_find_android_format_placeholders(attr_val),
                            language="xml",
                        )
                    )

                if not self_closing:
                    stack.append((tag_name, tag_id))
                continue

        seg_start = i
        i += 1
        while i < n and content[i] != "<":
            i += 1
        emit_resource_text(content[seg_start:i], seg_start, i)

    return entries


class AndroidXmlExtractor:
    """Static source text extractor for Android layout and resource XML files."""

    language = "xml"
    extensions = (".xml",)
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ()

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_xml(content, file=file, mode=mode)
