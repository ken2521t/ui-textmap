"""Pure-Python JavaScript / TypeScript / JSX / TSX static source text extractor."""
from dataclasses import dataclass, field
import re

from ..mapping import source_entry
from .common import (
    COMMON_IGNORED_UI_ARGS,
    DEFAULT_EXCLUDE_DIRS,
    is_non_ui_string_value,
    is_ui_named_arg,
    line_starts,
    offset_to_line_col,
    skip_block_comment,
    skip_line_comment,
    validate_mode,
)

_UI_ATTRS_AND_PROPS = {
    "title",
    "subtitle",
    "label",
    "labelText",
    "hintText",
    "helperText",
    "errorText",
    "placeholder",
    "alt",
    "aria-label",
    "aria-placeholder",
    "ariaLabel",
    "ariaPlaceholder",
    "tooltip",
    "message",
    "text",
    "confirmText",
    "cancelText",
    "okText",
    "closeText",
    "doneText",
    "saveText",
    "emptyText",
    "buttonText",
    "caption",
    "heading",
    "description",
    "hint",
}

_IGNORED_JS_PROPS = COMMON_IGNORED_UI_ARGS | {
    "className",
    "class",
    "id",
    "href",
    "src",
    "to",
    "path",
    "route",
    "name",
    "type",
    "role",
    "color",
    "variant",
    "size",
    "icon",
    "method",
    "url",
    "endpoint",
    "testId",
    "data-testid",
    "data-cy",
    "aria-describedby",
    "aria-labelledby",
    "htmlFor",
}

_UI_CALLS = {
    "alert",
    "confirm",
    "prompt",
    "toast",
    "showToast",
    "Text",
}

_CALL_SPECIFIC_ARG_INDICES = {
    "alert": {0},
    "confirm": {0},
    "prompt": {0, 1},
    "toast": {0},
    "toast.success": {0},
    "toast.error": {0},
    "toast.info": {0},
    "toast.warning": {0},
    "Alert.alert": {0, 1},
    "Text": {0},
}

_IGNORED_CALLS = {
    "require",
    "import",
    "console",
    "log",
    "warn",
    "error",
    "info",
    "debug",
    "trace",
    "assert",
    "RegExp",
    "Error",
    "TypeError",
    "RangeError",
    "SyntaxError",
    "fetch",
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "getItem",
    "setItem",
    "removeItem",
    "querySelector",
    "querySelectorAll",
    "getElementById",
    "addEventListener",
    "removeEventListener",
    "includes",
    "startsWith",
    "endsWith",
    "indexOf",
    "lastIndexOf",
    "split",
    "join",
    "replace",
    "replaceAll",
    "match",
    "matchAll",
    "search",
    "slice",
    "substring",
    "trim",
    "t",
    "tr",
    "translate",
    "useTranslation",
}

_IGNORED_NAMESPACE_OWNERS = {
    "console",
    "localStorage",
    "sessionStorage",
    "JSON",
    "Math",
    "Object",
    "Array",
    "RegExp",
    "URL",
    "axios",
    "window",
    "document",
    "process",
    "fs",
    "path",
}

_NON_UI_STRING_METHODS = {
    "includes",
    "startsWith",
    "endsWith",
    "split",
    "toLowerCase",
    "toUpperCase",
    "indexOf",
    "lastIndexOf",
    "replace",
    "replaceAll",
    "match",
    "trim",
    "localeCompare",
    "slice",
    "substring",
}

_REGEX_PREV_KEYWORDS = {
    "return",
    "typeof",
    "void",
    "delete",
    "throw",
    "case",
    "in",
    "instanceof",
    "of",
    "await",
    "yield",
    "new",
    "else",
    "do",
}

_JSX_EXPR_PREV_KEYWORDS = {
    "return",
    "yield",
    "await",
    "else",
    "case",
    "throw",
    "in",
    "of",
}

_KNOWN_HTML_JSX_TAGS = {
    "a",
    "abbr",
    "address",
    "article",
    "aside",
    "b",
    "blockquote",
    "button",
    "caption",
    "cite",
    "code",
    "dd",
    "del",
    "details",
    "dfn",
    "dialog",
    "div",
    "dl",
    "dt",
    "em",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "i",
    "img",
    "input",
    "ins",
    "kbd",
    "label",
    "legend",
    "li",
    "main",
    "mark",
    "menu",
    "nav",
    "ol",
    "optgroup",
    "option",
    "output",
    "p",
    "pre",
    "q",
    "s",
    "samp",
    "section",
    "select",
    "small",
    "span",
    "strong",
    "sub",
    "summary",
    "sup",
    "table",
    "tbody",
    "td",
    "textarea",
    "tfoot",
    "th",
    "thead",
    "time",
    "title",
    "tr",
    "u",
    "ul",
}

_SIMPLE_ESCAPES = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "0": "\0",
    "\\": "\\",
    "'": "'",
    '"': '"',
    "`": "`",
    "$": "$",
}


@dataclass
class _JsFrame:
    kind: str  # "call", "group", "subscript", "list", "object", "block", "jsx", "jsx_expr", "jsx_attr"
    name: str | None = None
    full_callee: str | None = None
    arg_index: int = 0
    prop_name: str | None = None
    ternary_depth: int = 0
    is_ignored_call: bool = False
    tag_name: str | None = None
    attr_name: str | None = None
    in_jsx_children: bool = False


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch in ("_", "$")


def _is_ident_part(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", "$")


def _decode_escape(content: str, i: int) -> tuple[str, int]:
    n = len(content)
    if i >= n:
        return "\\", i
    ch = content[i]
    if ch == "\r":
        if i + 1 < n and content[i + 1] == "\n":
            return "", i + 2
        return "", i + 1
    if ch == "\n":
        return "", i + 1
    if ch in _SIMPLE_ESCAPES:
        return _SIMPLE_ESCAPES[ch], i + 1
    if ch == "x" and i + 2 < n:
        hx = content[i + 1 : i + 3]
        if all(c in "0123456789abcdefABCDEF" for c in hx):
            return chr(int(hx, 16)), i + 3
    if ch == "u":
        if i + 1 < n and content[i + 1] == "{":
            close = content.find("}", i + 2)
            if close != -1 and 1 <= close - (i + 2) <= 6:
                hx = content[i + 2 : close]
                if all(c in "0123456789abcdefABCDEF" for c in hx):
                    code = int(hx, 16)
                    if code <= 0x10FFFF:
                        return chr(code), close + 1
        elif i + 4 < n:
            hx = content[i + 1 : i + 5]
            if all(c in "0123456789abcdefABCDEF" for c in hx):
                return chr(int(hx, 16)), i + 5
    return ch, i + 1


def _scan_quoted_string(content: str, start: int) -> tuple[str, int]:
    n = len(content)
    quote = content[start]
    j = start + 1
    chars: list[str] = []
    while j < n:
        ch = content[j]
        if ch == quote:
            return "".join(chars), j + 1
        if ch == "\n":
            return "".join(chars), j
        if ch == "\\":
            dec, j = _decode_escape(content, j + 1)
            chars.append(dec)
            continue
        chars.append(ch)
        j += 1
    return "".join(chars), j


def _skip_regex_literal(content: str, start: int) -> int:
    n = len(content)
    j = start + 1
    in_class = False
    while j < n:
        ch = content[j]
        if ch == "\n":
            return start + 1
        if ch == "\\":
            j += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            j += 1
            while j < n and content[j].isalpha():
                j += 1
            return j
        j += 1
    return j


def _scan_template_expr(content: str, brace_idx: int) -> int:
    n = len(content)
    depth = 1
    i = brace_idx + 1
    expect_regex = True
    while i < n and depth > 0:
        ch = content[i]
        if ch.isspace():
            i += 1
            continue
        if content[i : i + 2] == "//":
            i = skip_line_comment(content, i + 2)
            continue
        if content[i : i + 2] == "/*":
            i = skip_block_comment(content, i)
            continue
        if ch in ("'", '"'):
            _, i = _scan_quoted_string(content, i)
            expect_regex = False
            continue
        if ch == "`":
            _, _, i = _scan_template_literal(content, i)
            expect_regex = False
            continue
        if ch == "/" and expect_regex:
            i = _skip_regex_literal(content, i)
            expect_regex = False
            continue
        if ch == "{":
            depth += 1
            expect_regex = True
            i += 1
            continue
        if ch == "}":
            depth -= 1
            expect_regex = False
            i += 1
            continue
        if _is_ident_start(ch):
            k = i + 1
            while k < n and _is_ident_part(content[k]):
                k += 1
            ident = content[i:k]
            expect_regex = ident in _REGEX_PREV_KEYWORDS
            i = k
            continue
        if ch.isdigit():
            k = i + 1
            while k < n and (content[k].isalnum() or content[k] in "._"):
                k += 1
            expect_regex = False
            i = k
            continue
        expect_regex = ch not in (")", "]")
        i += 1
    return i


def _scan_template_literal(content: str, start: int) -> tuple[str, list[dict], int]:
    n = len(content)
    j = start + 1
    chars: list[str] = []
    interpolations: list[dict] = []
    while j < n:
        ch = content[j]
        if ch == "`":
            return "".join(chars), interpolations, j + 1
        if ch == "\\":
            dec, j = _decode_escape(content, j + 1)
            chars.append(dec)
            continue
        if ch == "$" and j + 1 < n and content[j + 1] == "{":
            end_expr = _scan_template_expr(content, j + 1)
            raw = content[j:end_expr]
            if end_expr > j + 2 and content[end_expr - 1] == "}":
                expr = content[j + 2 : end_expr - 1].strip()
            else:
                expr = content[j + 2 : end_expr].strip()
            out_start = sum(len(part) for part in chars)
            chars.append(raw)
            interpolations.append(
                {
                    "raw": raw,
                    "expression": expr,
                    "kind": "expression",
                    "start": out_start,
                    "end": out_start + len(raw),
                }
            )
            j = end_expr
            continue
        chars.append(ch)
        j += 1
    return "".join(chars), interpolations, j


def _peek_non_ws(content: str, i: int) -> int:
    n = len(content)
    while i < n:
        if content[i].isspace():
            i += 1
            continue
        if content[i : i + 2] == "//":
            i = skip_line_comment(content, i + 2)
            continue
        if content[i : i + 2] == "/*":
            i = skip_block_comment(content, i)
            continue
        break
    return i


def _looks_like_jsx_open(content: str, lt_idx: int) -> bool:
    """Return True if '<' at lt_idx starts a JSX opening tag or fragment '<>'."""
    n = len(content)
    if lt_idx + 1 >= n:
        return False
    if content[lt_idx : lt_idx + 2] == "<>":
        return True
    nxt = content[lt_idx + 1]
    if not (nxt.isalpha() or nxt == "_"):
        return False

    # Read tag name (`Button`, `Icons.Home`, `div`, `h1`).
    j = lt_idx + 1
    while j < n and (content[j].isalnum() or content[j] in ("_", ".", "-", ":")):
        j += 1
    tag_name = content[lt_idx + 1 : j]
    root_tag = tag_name.split(".")[0]
    if not (root_tag[0].isupper() or root_tag in _KNOWN_HTML_JSX_TAGS):
        return False

    after = _peek_non_ws(content, j)
    if after >= n:
        return False
    if content[after] == ",":
        return False
    if content[after : after + 7] == "extends":
        return False
    if content[after] == ">":
        after_gt = _peek_non_ws(content, after + 1)
        # Reject TypeScript generic arrow `<T>(x) => ...` or generic call `<T>(...)`.
        if after_gt < n and content[after_gt] == "(":
            return False
        return True
    if content[after : after + 2] == "/>":
        return True
    if content[after] == "{" or _is_ident_start(content[after]):
        return True
    return False


def _context_from_frames(frames: list[_JsFrame]) -> list[str]:
    ctx: list[str] = []
    for frame in frames:
        if frame.kind in ("type_decl", "func_decl") and frame.name:
            ctx.append(frame.name)
        elif frame.kind == "jsx" and frame.tag_name and frame.tag_name != "<>":
            ctx.append(frame.tag_name)
        elif frame.kind == "jsx_attr" and frame.attr_name:
            ctx.append(frame.attr_name)
        elif frame.kind == "call":
            if frame.name:
                ctx.append(frame.name)
            if frame.prop_name:
                ctx.append(frame.prop_name)
        elif frame.kind == "object" and frame.prop_name:
            ctx.append(frame.prop_name)
    return ctx


def _is_ignored_js_call(call_name: str | None, full_callee: str | None) -> bool:
    if not call_name:
        return False
    if call_name in _IGNORED_CALLS:
        return True
    if call_name.endswith("Error"):
        return True
    if full_callee:
        parts = full_callee.split(".")
        if parts[0] in _IGNORED_NAMESPACE_OWNERS or parts[-1] in _IGNORED_CALLS:
            return True
    return False


def _find_js_decl_scope(content: str, brace_idx: int, prev_tokens: list[tuple[str, str]]) -> tuple[str, str] | None:
    """Identify enclosing class or function/component name before '{'."""
    if not prev_tokens:
        return None
    # Check `class Name ... {`
    k = len(prev_tokens) - 1
    while k >= 0 and prev_tokens[k][1] not in (";", "{", "}"):
        if prev_tokens[k] == ("IDENT", "class") and k + 1 < len(prev_tokens) and prev_tokens[k + 1][0] == "IDENT":
            return ("type_decl", prev_tokens[k + 1][1])
        k -= 1
    # Check `function name(...) {` or method `name(...) {`
    if prev_tokens[-1][1] == ")":
        depth = 1
        p = len(prev_tokens) - 2
        while p >= 0 and depth > 0:
            if prev_tokens[p][1] == ")":
                depth += 1
            elif prev_tokens[p][1] == "(":
                depth -= 1
            p -= 1
        if p >= 0 and prev_tokens[p][0] == "IDENT":
            name = prev_tokens[p][1]
            if name not in {"if", "for", "while", "switch", "catch"} and (p == 0 or prev_tokens[p - 1][1] != "."):
                return ("func_decl", name)
    return None


def _is_comparison_or_method_at(content: str, start: int, end: int, prev_tok: tuple[str, str] | None) -> bool:
    if prev_tok and prev_tok[1] in ("==", "===", "!=", "!==", "case"):
        return True
    after = _peek_non_ws(content, end)
    for op in ("===", "!==", "==", "!="):
        if content[after : after + len(op)] == op:
            return True
    if after < len(content) and content[after] == ".":
        m_start = _peek_non_ws(content, after + 1)
        k = m_start
        while k < len(content) and _is_ident_part(content[k]):
            k += 1
        if content[m_start:k] in _NON_UI_STRING_METHODS:
            return True
    if content[after : after + 2] == "?.":
        m_start = _peek_non_ws(content, after + 2)
        k = m_start
        while k < len(content) and _is_ident_part(content[k]):
            k += 1
        if content[m_start:k] in _NON_UI_STRING_METHODS:
            return True
    return False


def _evaluate_js_ui_string(
    text: str,
    frames: list[_JsFrame],
    *,
    is_comparison: bool,
    prop_key: str | None,
) -> tuple[bool, str, str | None]:
    if is_non_ui_string_value(text) or is_comparison:
        return False, "string-literal", None

    for frame in reversed(frames):
        if frame.kind in ("group",):
            continue
        if frame.kind == "subscript":
            return False, "string-literal", None
        if frame.kind == "jsx_attr":
            attr = frame.attr_name or ""
            tag = frame.tag_name or "jsx"
            if is_ui_named_arg(attr, _UI_ATTRS_AND_PROPS, _IGNORED_JS_PROPS):
                return True, tag, attr
            return False, tag, attr
        if frame.kind == "jsx_expr":
            parent_tag = frame.tag_name or "jsx"
            return True, parent_tag, None
        if frame.kind == "object":
            key = prop_key or frame.prop_name
            if key and is_ui_named_arg(key, _UI_ATTRS_AND_PROPS, _IGNORED_JS_PROPS):
                return True, "object-property", key
            return False, "string-literal", key
        if frame.kind == "call":
            if frame.is_ignored_call:
                return False, frame.name or "call", None
            key = prop_key or frame.prop_name
            if key:
                if is_ui_named_arg(key, _UI_ATTRS_AND_PROPS, _IGNORED_JS_PROPS):
                    return True, frame.name or "call", key
                return False, frame.name or "call", key
            callee_key = frame.full_callee if frame.full_callee in _CALL_SPECIFIC_ARG_INDICES else frame.name
            allowed_indices = _CALL_SPECIFIC_ARG_INDICES.get(callee_key or "")
            if allowed_indices and frame.arg_index in allowed_indices:
                return True, frame.name or "call", None
            return False, frame.name or "call", None
        if frame.kind in ("list", "block", "type_decl", "func_decl", "jsx"):
            return False, "string-literal", None

    return False, "string-literal", None


def extract_javascript(
    content: str,
    *,
    file: str = "<memory>",
    mode: str = "ui",
    language: str = "javascript",
    typescript: bool = False,
) -> list[dict]:
    """Extract mapped text entries from JS/TS/JSX/TSX source content."""
    validate_mode(mode)
    starts = line_starts(content)
    n = len(content)
    entries: list[dict] = []
    frames: list[_JsFrame] = []
    recent_tokens: list[tuple[str, str]] = []

    i = 0
    in_import_export = False
    expect_regex = True
    expect_jsx = True
    at_statement_boundary = True
    current_prop_key: str | None = None
    arrow_func: str | None = None
    arrow_depth: int | None = None

    def push_tok(kind: str, val: str) -> None:
        recent_tokens.append((kind, val))
        if len(recent_tokens) > 64:
            del recent_tokens[0]

    def prev_tok() -> tuple[str, str] | None:
        return recent_tokens[-1] if recent_tokens else None

    def record_entry(
        text: str,
        *,
        start: int,
        end: int,
        role: str,
        origin: str,
        identifier: str | None = None,
        interpolations: list[dict] | None = None,
        extra_context: list[str] | None = None,
    ) -> None:
        line, col = offset_to_line_col(starts, start)
        ctx = _context_from_frames(frames)
        if arrow_func and arrow_func not in ctx:
            ctx.append(arrow_func)
        if extra_context:
            for item in extra_context:
                if item and item not in ctx:
                    ctx.append(item)
        entries.append(
            source_entry(
                text,
                file=file,
                line=line,
                column=col,
                start_offset=start,
                end_offset=end,
                role=role,
                origin=origin,
                context=ctx,
                identifier=identifier,
                interpolations=interpolations,
                language=language,
            )
        )

    def scan_jsx_children() -> None:
        nonlocal i, expect_regex, expect_jsx
        while i < n:
            if content[i] == "{":
                if content[i : i + 3] == "{/*":
                    close = content.find("*/}", i + 3)
                    i = close + 3 if close != -1 else n
                    continue
                parent_tag = next((f.tag_name for f in reversed(frames) if f.kind == "jsx"), "jsx")
                frames.append(_JsFrame(kind="jsx_expr", tag_name=parent_tag))
                push_tok("PUNCT", "{")
                expect_regex = True
                expect_jsx = True
                i += 1
                return
            if content[i] == "<":
                if content[i : i + 2] == "</":
                    close = content.find(">", i + 2)
                    if frames and frames[-1].kind == "jsx":
                        frames.pop()
                    i = close + 1 if close != -1 else n
                    if frames and frames[-1].kind == "jsx":
                        continue
                    expect_regex = False
                    expect_jsx = False
                    return
                if _looks_like_jsx_open(content, i):
                    scan_jsx_opening_tag()
                    if frames and frames[-1].kind == "jsx":
                        continue
                    return
            # Read text up to next '<' or '{'
            seg_start = i
            while i < n and content[i] not in ("<", "{"):
                i += 1
            raw_seg = content[seg_start:i]
            stripped = raw_seg.strip()
            if stripped:
                lead = len(raw_seg) - len(raw_seg.lstrip())
                trail = len(raw_seg) - len(raw_seg.rstrip())
                text_start = seg_start + lead
                text_end = i - trail
                normalized = re.sub(r"[ \t]*\r?\n[ \t]*", " ", stripped)
                parent_tag = next((f.tag_name for f in reversed(frames) if f.kind == "jsx"), "jsx")
                if mode == "all" or not is_non_ui_string_value(normalized):
                    record_entry(
                        normalized,
                        start=text_start,
                        end=text_end,
                        role=parent_tag or "jsx",
                        origin="jsx-text",
                    )

    def scan_jsx_opening_tag() -> None:
        nonlocal i, expect_regex, expect_jsx
        if content[i : i + 2] == "<>":
            frames.append(_JsFrame(kind="jsx", tag_name="<>", in_jsx_children=True))
            i += 2
            scan_jsx_children()
            return

        j = i + 1
        while j < n and (content[j].isalnum() or content[j] in ("_", ".", "-", ":")):
            j += 1
        tag_name = content[i + 1 : j]
        i = j
        attrs: dict[str, str] = {}
        self_closing = False

        while i < n:
            if content[i].isspace():
                i += 1
                continue
            if content[i : i + 2] == "//":
                i = skip_line_comment(content, i + 2)
                continue
            if content[i : i + 2] == "/*":
                i = skip_block_comment(content, i)
                continue
            if content[i : i + 2] == "/>":
                self_closing = True
                i += 2
                break
            if content[i] == ">":
                i += 1
                break
            if content[i] == "{":
                # Spread prop `{...props}`
                i = _scan_template_expr(content, i)
                continue
            if _is_ident_start(content[i]):
                a_start = i
                i += 1
                while i < n and (content[i].isalnum() or content[i] in ("_", "-", "$", ":")):
                    i += 1
                attr_name = content[a_start:i]
                i = _peek_non_ws(content, i)
                if i < n and content[i] == "=":
                    i = _peek_non_ws(content, i + 1)
                    if i < n and content[i] in ("'", '"'):
                        val_start = i
                        val, next_i = _scan_quoted_string(content, i)
                        attrs[attr_name] = val
                        i = next_i
                        if mode == "all":
                            if val:
                                record_entry(val, start=val_start, end=next_i, role=tag_name, origin="jsx-attribute", identifier=attr_name, extra_context=[tag_name, attr_name])
                        else:
                            is_button_val = (
                                attr_name == "value"
                                and (
                                    tag_name.lower() == "button"
                                    or (tag_name.lower() == "input" and attrs.get("type", "").lower() in {"button", "submit", "reset"})
                                )
                            )
                            if (is_ui_named_arg(attr_name, _UI_ATTRS_AND_PROPS, _IGNORED_JS_PROPS) or is_button_val) and not is_non_ui_string_value(val):
                                record_entry(val, start=val_start, end=next_i, role=tag_name, origin="jsx-attribute", identifier=attr_name, extra_context=[tag_name, attr_name])
                        continue
                    if i < n and content[i] == "{":
                        # JSX expression inside attribute `attr={...}`
                        frames.append(_JsFrame(kind="jsx", tag_name=tag_name))
                        frames.append(_JsFrame(kind="jsx_attr", tag_name=tag_name, attr_name=attr_name))
                        push_tok("PUNCT", "{")
                        expect_regex = True
                        expect_jsx = True
                        i += 1
                        return
                else:
                    attrs[attr_name] = "true"
                continue
            i += 1

        if not self_closing:
            frames.append(_JsFrame(kind="jsx", tag_name=tag_name, in_jsx_children=True))
            scan_jsx_children()
        else:
            expect_regex = False
            expect_jsx = False

    while i < n:
        ch = content[i]
        if ch.isspace():
            if ch == "\n":
                at_statement_boundary = True
            i += 1
            continue
        if content[i : i + 2] == "//":
            i = skip_line_comment(content, i + 2)
            continue
        if content[i : i + 2] == "/*":
            i = skip_block_comment(content, i)
            continue

        if not frames and content[i : i + 2] == "//":
            i = skip_line_comment(content, i + 2)
            continue

        # Import / Export directives at top-level.
        if in_import_export:
            if ch == ";":
                in_import_export = False
                expect_regex = True
                expect_jsx = True
                push_tok("PUNCT", ";")
                i += 1
                continue
            if ch in ("'", '"'):
                _, i = _scan_quoted_string(content, i)
                expect_regex = False
                in_import_export = False
                continue
            if ch == "\n":
                i += 1
                continue

        if ch in ("'", '"'):
            str_start = i
            text, next_i = _scan_quoted_string(content, i)
            is_cmp = _is_comparison_or_method_at(content, str_start, next_i, prev_tok())
            if mode == "all":
                if text:
                    record_entry(
                        text,
                        start=str_start,
                        end=next_i,
                        role=frames[-1].name if frames and frames[-1].kind == "call" and frames[-1].name else "string-literal",
                        origin="js-string",
                        identifier=current_prop_key or (frames[-1].attr_name if frames and frames[-1].kind == "jsx_attr" else None),
                    )
            else:
                keep, role, identifier = _evaluate_js_ui_string(
                    text, frames, is_comparison=is_cmp, prop_key=current_prop_key
                )
                if keep:
                    origin = "jsx-attribute" if any(f.kind == "jsx_attr" for f in frames[-1:]) else "js-string"
                    record_entry(
                        text,
                        start=str_start,
                        end=next_i,
                        role=role,
                        origin=origin,
                        identifier=identifier,
                    )
            push_tok("STRING", text)
            current_prop_key = None
            expect_regex = False
            expect_jsx = False
            i = next_i
            continue

        if ch == "`":
            tpl_start = i
            text, interps, next_i = _scan_template_literal(content, i)
            is_cmp = _is_comparison_or_method_at(content, tpl_start, next_i, prev_tok())
            if mode == "all":
                if text:
                    record_entry(
                        text,
                        start=tpl_start,
                        end=next_i,
                        role=frames[-1].name if frames and frames[-1].kind == "call" and frames[-1].name else "string-literal",
                        origin="js-template-literal",
                        identifier=current_prop_key,
                        interpolations=interps,
                    )
            else:
                keep, role, identifier = _evaluate_js_ui_string(
                    text, frames, is_comparison=is_cmp, prop_key=current_prop_key
                )
                if keep:
                    record_entry(
                        text,
                        start=tpl_start,
                        end=next_i,
                        role=role,
                        origin="js-template-literal",
                        identifier=identifier,
                        interpolations=interps,
                    )
            push_tok("STRING", text)
            current_prop_key = None
            expect_regex = False
            expect_jsx = False
            i = next_i
            continue

        if ch == "/" and expect_regex:
            i = _skip_regex_literal(content, i)
            push_tok("REGEX", "/")
            expect_regex = False
            expect_jsx = False
            continue

        if ch == "<" and expect_jsx and _looks_like_jsx_open(content, i):
            scan_jsx_opening_tag()
            continue

        if ch == "(":
            # Identify callee if preceded by identifier or member chain.
            callee = None
            full_callee = None
            if recent_tokens and recent_tokens[-1][0] == "IDENT":
                parts = [recent_tokens[-1][1]]
                k = len(recent_tokens) - 2
                while k >= 1 and recent_tokens[k][1] in (".", "?.") and recent_tokens[k - 1][0] == "IDENT":
                    parts.append(recent_tokens[k - 1][1])
                    k -= 2
                parts.reverse()
                full_callee = ".".join(parts)
                callee = parts[-1]
            if callee is not None and callee not in {"if", "for", "while", "switch", "catch"}:
                frames.append(
                    _JsFrame(
                        kind="call",
                        name=callee,
                        full_callee=full_callee,
                        is_ignored_call=_is_ignored_js_call(callee, full_callee),
                    )
                )
            else:
                frames.append(_JsFrame(kind="group"))
            push_tok("PUNCT", "(")
            expect_regex = True
            expect_jsx = True
            current_prop_key = None
            i += 1
            continue

        if ch == "[":
            prev = prev_tok()
            is_sub = prev is not None and (prev[0] in ("IDENT", "STRING") or prev[1] in (")", "]"))
            frames.append(_JsFrame(kind="subscript" if is_sub else "list"))
            push_tok("PUNCT", "[")
            expect_regex = True
            expect_jsx = True
            current_prop_key = None
            i += 1
            continue

        if ch == "{":
            prev = prev_tok()
            if prev and prev[1] in ("=", ":", "(", "[", ",", "?", "return", "=>", "&&", "||", "??"):
                frames.append(_JsFrame(kind="object"))
            else:
                decl = _find_js_decl_scope(content, i, recent_tokens)
                if decl is not None:
                    frames.append(_JsFrame(kind=decl[0], name=decl[1]))
                else:
                    frames.append(_JsFrame(kind="block"))
            push_tok("PUNCT", "{")
            expect_regex = True
            expect_jsx = True
            current_prop_key = None
            i += 1
            continue

        if ch in (")", "]", "}"):
            popped = frames.pop() if frames else None
            push_tok("PUNCT", ch)
            if ch == "}" and popped is not None:
                if popped.kind == "jsx_expr":
                    i += 1
                    scan_jsx_children()
                    continue
                if popped.kind == "jsx_attr":
                    # Resume parsing remaining attributes inside the JSX opening tag.
                    # After `}`, continue scanning the rest of `<Tag ...>` until `>` or `/>`.
                    i += 1
                    self_closing = False
                    tag_name = popped.tag_name or "jsx"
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
                        if content[i] == "{":
                            i = _scan_template_expr(content, i)
                            continue
                        if _is_ident_start(content[i]):
                            a_start = i
                            i += 1
                            while i < n and (content[i].isalnum() or content[i] in ("_", "-", "$", ":")):
                                i += 1
                            attr_name = content[a_start:i]
                            i = _peek_non_ws(content, i)
                            if i < n and content[i] == "=":
                                i = _peek_non_ws(content, i + 1)
                                if i < n and content[i] in ("'", '"'):
                                    val_start = i
                                    val, next_i = _scan_quoted_string(content, i)
                                    i = next_i
                                    if (mode == "all" and val) or (
                                        mode == "ui"
                                        and is_ui_named_arg(attr_name, _UI_ATTRS_AND_PROPS, _IGNORED_JS_PROPS)
                                        and not is_non_ui_string_value(val)
                                    ):
                                        record_entry(val, start=val_start, end=next_i, role=tag_name, origin="jsx-attribute", identifier=attr_name, extra_context=[tag_name, attr_name])
                                    continue
                                if i < n and content[i] == "{":
                                    frames.append(_JsFrame(kind="jsx_attr", tag_name=tag_name, attr_name=attr_name))
                                    push_tok("PUNCT", "{")
                                    expect_regex = True
                                    expect_jsx = True
                                    i += 1
                                    break
                            continue
                        i += 1
                    else:
                        if frames and frames[-1].kind == "jsx":
                            frames.pop()
                        continue
                    if frames and frames[-1].kind == "jsx_attr":
                        continue
                    if not self_closing:
                        scan_jsx_children()
                    else:
                        if frames and frames[-1].kind == "jsx":
                            frames.pop()
                    continue
                if arrow_depth is not None and len(frames) < arrow_depth:
                    arrow_func = None
                    arrow_depth = None
            current_prop_key = None
            expect_regex = False
            expect_jsx = False
            i += 1
            continue

        if ch == ";":
            if frames and frames[-1].kind == "object":
                pass
            if arrow_depth is not None and len(frames) == arrow_depth:
                arrow_func = None
                arrow_depth = None
            current_prop_key = None
            push_tok("PUNCT", ";")
            expect_regex = True
            expect_jsx = True
            i += 1
            continue

        if content[i : i + 2] == "=>":
            # Detect `const Name = (...) => ...`
            if len(recent_tokens) >= 4:
                depth = 0
                p = len(recent_tokens) - 1
                if recent_tokens[p][1] == ")":
                    depth = 1
                    p -= 1
                    while p >= 0 and depth > 0:
                        if recent_tokens[p][1] == ")":
                            depth += 1
                        elif recent_tokens[p][1] == "(":
                            depth -= 1
                        p -= 1
                    if p >= 1 and recent_tokens[p][1] == "=" and recent_tokens[p - 1][0] == "IDENT":
                        arrow_func = recent_tokens[p - 1][1]
                        arrow_depth = len(frames)
            push_tok("OP", "=>")
            expect_regex = True
            expect_jsx = True
            i += 2
            continue

        if ch == ",":
            if frames and frames[-1].kind == "call":
                frames[-1].arg_index += 1
                frames[-1].prop_name = None
                frames[-1].ternary_depth = 0
            elif frames and frames[-1].kind == "object":
                frames[-1].prop_name = None
                frames[-1].ternary_depth = 0
            current_prop_key = None
            push_tok("PUNCT", ",")
            expect_regex = True
            expect_jsx = True
            i += 1
            continue

        if ch == "?":
            if frames and frames[-1].kind in ("call", "object"):
                frames[-1].ternary_depth += 1
            push_tok("OP", "?")
            expect_regex = True
            expect_jsx = True
            i += 1
            continue

        if ch == ":":
            if frames and frames[-1].kind in ("call", "object") and frames[-1].ternary_depth > 0:
                frames[-1].ternary_depth -= 1
            elif frames and frames[-1].kind == "object" and recent_tokens and recent_tokens[-1][0] == "IDENT":
                key_name = recent_tokens[-1][1]
                current_prop_key = key_name
                frames[-1].prop_name = key_name
            push_tok("PUNCT", ":")
            expect_regex = True
            expect_jsx = True
            i += 1
            continue

        if _is_ident_start(ch):
            k = i + 1
            while k < n and _is_ident_part(content[k]):
                k += 1
            ident = content[i:k]
            if not frames and ident in ("import", "export") and (at_statement_boundary or not recent_tokens or recent_tokens[-1][1] in (";", "}")):
                # Only treat as module import/export directive if followed by quote, {, *, type, or identifier.
                after_kw = _peek_non_ws(content, k)
                if ident == "import" and after_kw < n and content[after_kw] != "(":
                    in_import_export = True
                elif ident == "export" and after_kw < n and content[after_kw] in ("*", "{"):
                    # `export { ... } from '...'`
                    in_import_export = True
            push_tok("IDENT", ident)
            at_statement_boundary = False
            expect_regex = ident in _REGEX_PREV_KEYWORDS
            expect_jsx = ident in _JSX_EXPR_PREV_KEYWORDS
            i = k
            continue

        if ch.isdigit():
            k = i + 1
            while k < n and (content[k].isalnum() or content[k] in "._"):
                k += 1
            push_tok("NUMBER", content[i:k])
            expect_regex = False
            expect_jsx = False
            i = k
            continue

        # Multi-character operators.
        matched_op = None
        for op in ("===", "!==", "??=", "&&=", "||=", "==", "!=", "??", "&&", "||", "?.", "<=", ">=", "++", "--"):
            if content[i : i + len(op)] == op:
                matched_op = op
                break
        if matched_op:
            push_tok("OP", matched_op)
            expect_regex = matched_op not in ("++", "--")
            expect_jsx = matched_op in ("==", "===", "!=", "!==", "??", "&&", "||")
            i += len(matched_op)
            continue

        push_tok("OP", ch)
        expect_regex = ch not in (")", "]")
        expect_jsx = ch in ("=", "!", "&", "|", "?")
        i += 1

    return entries


class JavaScriptExtractor:
    """Static source text extractor for JavaScript and JSX files."""

    language = "javascript"
    extensions = (".js", ".jsx")
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ("*.min.js", "*.bundle.js")

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_javascript(content, file=file, mode=mode, language=self.language, typescript=False)


class TypeScriptExtractor:
    """Static source text extractor for TypeScript and TSX files."""

    language = "typescript"
    extensions = (".ts", ".tsx")
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ("*.d.ts",)

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_javascript(content, file=file, mode=mode, language=self.language, typescript=True)
