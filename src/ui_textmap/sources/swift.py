"""Pure-Python Swift (SwiftUI & UIKit) static source text extractor."""
from dataclasses import dataclass, field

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

_UI_POSITIONAL_CALLS = {
    "Text",
    "Button",
    "Label",
    "TextField",
    "SecureField",
    "NavigationLink",
    "Toggle",
    "Picker",
    "Link",
    "Section",
    "Menu",
    "navigationTitle",
    "navigationBarTitle",
    "alert",
    "confirmationDialog",
    "badge",
    "help",
    "accessibilityLabel",
    "accessibilityHint",
    "accessibilityValue",
    "setTitle",
}

_UI_NAMED_ARGS = {
    "title",
    "message",
    "label",
    "text",
    "placeholder",
    "prompt",
    "subtitle",
    "header",
    "footer",
    "accessibilityLabel",
    "accessibilityHint",
    "confirmText",
    "cancelText",
}

_UI_SETTER_PROPS = {"text", "placeholder", "title", "message", "prompt", "accessibilityLabel", "accessibilityHint"}

_IGNORED_SWIFT_ARGS = COMMON_IGNORED_UI_ARGS | {"systemImage", "image", "for", "comment", "id", "identifier", "bundle"}

_IGNORED_CALLS = {
    "print",
    "debugPrint",
    "NSLog",
    "os_log",
    "assert",
    "precondition",
    "fatalError",
    "URL",
    "NSRegularExpression",
    "DateFormatter",
    "contains",
    "hasPrefix",
    "hasSuffix",
    "split",
    "joined",
}

_CONTROL_CALLS = {"if", "for", "while", "switch", "catch", "guard", "return", "throw"}
_NON_UI_STRING_METHODS = {"isEmpty", "contains", "hasPrefix", "hasSuffix", "split", "lowercased", "uppercased"}

_SIMPLE_ESCAPES = {"0": "\0", "\\": "\\", "t": "\t", "n": "\n", "r": "\r", '"': '"', "'": "'"}


@dataclass
class _SwToken:
    kind: str  # "IDENT", "STRING", "NUMBER", "PUNCT", "OP"
    value: str
    start: int
    end: int
    line: int
    column: int
    origin: str = "swift-string"
    interpolations: list[dict] = field(default_factory=list)


@dataclass
class _SwFrame:
    kind: str  # "call", "group", "subscript", "block", "type_decl", "func_decl"
    call_name: str | None = None
    arg_index: int = 0
    named_arg: str | None = None
    is_annotation: bool = False
    is_ignored_call: bool = False
    scope_name: str | None = None


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_"


def _is_ident_part(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _scan_paren_interp(content: str, open_paren: int) -> int:
    n = len(content)
    depth = 1
    i = open_paren + 1
    while i < n and depth > 0:
        ch = content[i]
        if ch == "(":
            depth += 1
            i += 1
        elif ch == ")":
            depth -= 1
            i += 1
        elif content[i : i + 2] == "//":
            i = skip_line_comment(content, i + 2)
        elif content[i : i + 2] == "/*":
            i = skip_block_comment(content, i, nested=True)
        elif ch == '"' or (ch == "#" and _starts_extended_string(content, i)):
            _, _, i = _scan_swift_string(content, i)
        else:
            i += 1
    return i


def _starts_extended_string(content: str, i: int) -> bool:
    n = len(content)
    k = i
    while k < n and content[k] == "#":
        k += 1
    return k > i and k < n and content[k] == '"'


def _decode_escape(content: str, i: int) -> tuple[str, int]:
    n = len(content)
    if i >= n:
        return "\\", i
    ch = content[i]
    if ch in _SIMPLE_ESCAPES:
        return _SIMPLE_ESCAPES[ch], i + 1
    if ch == "u" and i + 1 < n and content[i + 1] == "{":
        close = content.find("}", i + 2)
        if close != -1 and 1 <= close - (i + 2) <= 8:
            hx = content[i + 2 : close]
            if all(c in "0123456789abcdefABCDEF" for c in hx):
                code = int(hx, 16)
                if code <= 0x10FFFF:
                    return chr(code), close + 1
    return ch, i + 1


def _scan_swift_string(content: str, start: int) -> tuple[_SwToken, list[dict], int]:
    n = len(content)
    hash_count = 0
    while start + hash_count < n and content[start + hash_count] == "#":
        hash_count += 1
    qstart = start + hash_count
    is_triple = content[qstart : qstart + 3] == '"""'
    j = qstart + (3 if is_triple else 1)

    if is_triple:
        k = j
        while k < n and content[k] in (" ", "\t"):
            k += 1
        if k < n and content[k] == "\r":
            k += 1
        if k < n and content[k] == "\n":
            j = k + 1

    closing = ('"""' if is_triple else '"') + ("#" * hash_count)
    escape_prefix = "\\" + ("#" * hash_count)
    chars: list[str] = []
    interpolations: list[dict] = []

    while j < n:
        if content[j : j + len(closing)] == closing:
            if is_triple and chars and chars[-1] == "\n":
                chars.pop()
            j += len(closing)
            break
        if not is_triple and content[j] == "\n":
            break

        if content[j : j + len(escape_prefix)] == escape_prefix:
            after_esc = j + len(escape_prefix)
            if after_esc < n and content[after_esc] == "(":
                end_expr = _scan_paren_interp(content, after_esc)
                raw = content[j:end_expr]
                expr = content[after_esc + 1 : end_expr - 1].strip() if end_expr > after_esc + 1 and content[end_expr - 1] == ")" else content[after_esc + 1 : end_expr].strip()
                out_start = sum(len(part) for part in chars)
                chars.append(raw)
                interpolations.append(
                    {"raw": raw, "expression": expr, "kind": "expression", "start": out_start, "end": out_start + len(raw)}
                )
                j = end_expr
                continue
            dec, j = _decode_escape(content, after_esc)
            chars.append(dec)
            continue

        chars.append(content[j])
        j += 1

    origin = "swift-multiline-string" if is_triple else ("swift-raw-string" if hash_count else "swift-string")
    return _SwToken("STRING", "".join(chars), start, j, 0, 0, origin=origin, interpolations=interpolations), interpolations, j


def _tokenize_swift(content: str) -> list[_SwToken]:
    starts = line_starts(content)
    n = len(content)
    tokens: list[_SwToken] = []
    i = 0

    while i < n:
        ch = content[i]
        if ch.isspace():
            i += 1
            continue
        if content[i : i + 2] == "//":
            i = skip_line_comment(content, i + 2)
            continue
        if content[i : i + 2] == "/*":
            i = skip_block_comment(content, i, nested=True)
            continue

        line, col = offset_to_line_col(starts, i)

        if ch == '"' or (ch == "#" and _starts_extended_string(content, i)):
            tok, _, next_i = _scan_swift_string(content, i)
            tok.line = line
            tok.column = col
            tokens.append(tok)
            i = next_i
            continue

        if ch.isdigit():
            k = i + 1
            while k < n and (content[k].isalnum() or content[k] in "._"):
                k += 1
            tokens.append(_SwToken("NUMBER", content[i:k], i, k, line, col))
            i = k
            continue

        if _is_ident_start(ch):
            k = i + 1
            while k < n and _is_ident_part(content[k]):
                k += 1
            tokens.append(_SwToken("IDENT", content[i:k], i, k, line, col))
            i = k
            continue

        matched_op = None
        for op in ("===", "!==", "==", "!=", "->", "?.", "<=", ">=", "&&", "||", "??"):
            if content[i : i + len(op)] == op:
                matched_op = op
                break
        if matched_op:
            tokens.append(_SwToken("OP", matched_op, i, i + len(matched_op), line, col))
            i += len(matched_op)
            continue

        kind = "PUNCT" if ch in "()[]{}:;,." else "OP"
        tokens.append(_SwToken(kind, ch, i, i + 1, line, col))
        i += 1

    return tokens


def _extract_callee(tokens: list[_SwToken], paren_idx: int) -> tuple[str | None, str | None, bool]:
    idx = paren_idx - 1
    if idx < 0 or tokens[idx].kind != "IDENT":
        return None, None, False
    parts = [tokens[idx].value]
    j = idx - 1
    while j >= 1 and tokens[j].value in (".", "?.") and tokens[j - 1].kind == "IDENT":
        parts.append(tokens[j - 1].value)
        j -= 2
    is_ann = j >= 0 and tokens[j].value == "@"
    parts.reverse()
    return parts[-1], ".".join(parts), is_ann


def _is_ignored_swift_call(call_name: str | None, full_callee: str | None) -> bool:
    if not call_name:
        return False
    if call_name in _IGNORED_CALLS or call_name in _CONTROL_CALLS:
        return True
    if full_callee:
        parts = full_callee.split(".")
        if parts[0] in {"Logger", "UserDefaults", "Notification"} or parts[-1] in _IGNORED_CALLS:
            return True
    return False


def _find_decl_scope(tokens: list[_SwToken], brace_idx: int) -> tuple[str, str] | None:
    k = brace_idx - 1
    paren_depth = 0
    while k >= 0 and tokens[k].value not in (";", "{", "}"):
        if tokens[k].value == ")":
            paren_depth += 1
        elif tokens[k].value == "(":
            paren_depth = max(0, paren_depth - 1)
        elif paren_depth == 0 and tokens[k].kind == "IDENT" and tokens[k].value in ("struct", "class", "enum", "actor", "extension"):
            if k + 1 < brace_idx and tokens[k + 1].kind == "IDENT":
                return ("type_decl", tokens[k + 1].value)
        elif paren_depth == 0 and tokens[k].kind == "IDENT" and tokens[k].value == "func":
            if k + 1 < brace_idx and tokens[k + 1].kind == "IDENT":
                return ("func_decl", tokens[k + 1].value)
        elif paren_depth == 0 and tokens[k].kind == "IDENT" and tokens[k].value == "body":
            return ("func_decl", "body")
        k -= 1
    return None


def _is_comparison_or_method(tokens: list[_SwToken], idx: int) -> bool:
    prev_tok = tokens[idx - 1] if idx > 0 else None
    next_tok = tokens[idx + 1] if idx + 1 < len(tokens) else None
    if prev_tok and prev_tok.value in ("==", "!=", "case"):
        return True
    if next_tok and next_tok.value in ("==", "!="):
        return True
    if next_tok and next_tok.value in (".", "?.") and idx + 2 < len(tokens):
        if tokens[idx + 2].value in _NON_UI_STRING_METHODS:
            return True
    return False


def _assigned_property_name(tokens: list[_SwToken], idx: int) -> str | None:
    if idx >= 3 and tokens[idx - 1].value == "=" and tokens[idx - 2].kind == "IDENT" and tokens[idx - 3].value in (".", "?."):
        return tokens[idx - 2].value
    return None


def extract_swift(content: str, *, file: str = "<memory>", mode: str = "ui") -> list[dict]:
    """Extract mapped text entries from Swift source content."""
    validate_mode(mode)
    tokens = _tokenize_swift(content)
    frames: list[_SwFrame] = []
    entries: list[dict] = []
    n = len(tokens)
    i = 0

    def build_context() -> list[str]:
        ctx: list[str] = []
        for f in frames:
            if f.kind in ("type_decl", "func_decl") and f.scope_name:
                ctx.append(f.scope_name)
            elif f.kind == "call":
                if f.call_name:
                    ctx.append(f.call_name)
                if f.named_arg:
                    ctx.append(f.named_arg)
        return ctx

    while i < n:
        tok = tokens[i]

        if not frames and tok.kind == "IDENT" and tok.value == "import":
            stmt_line = tok.line
            i += 1
            while i < n and tokens[i].line == stmt_line and tokens[i].value != ";":
                i += 1
            if i < n and tokens[i].value == ";":
                i += 1
            continue

        if tok.value == "(":
            call_name, full_callee, is_ann = _extract_callee(tokens, i)
            if call_name is not None:
                frames.append(
                    _SwFrame(
                        kind="call",
                        call_name=call_name,
                        is_annotation=is_ann,
                        is_ignored_call=_is_ignored_swift_call(call_name, full_callee),
                    )
                )
            else:
                frames.append(_SwFrame(kind="group"))
            i += 1
            continue

        if tok.value == "[":
            prev = tokens[i - 1] if i > 0 else None
            is_sub = prev is not None and (prev.kind in ("IDENT", "STRING") or prev.value in (")", "]"))
            frames.append(_SwFrame(kind="subscript" if is_sub else "list"))
            i += 1
            continue

        if tok.value == "{":
            decl = _find_decl_scope(tokens, i)
            if decl is not None:
                frames.append(_SwFrame(kind=decl[0], scope_name=decl[1]))
            else:
                frames.append(_SwFrame(kind="block"))
            i += 1
            continue

        if tok.value in (")", "]", "}"):
            if frames:
                frames.pop()
            i += 1
            continue

        if frames and frames[-1].kind == "call":
            top = frames[-1]
            if tok.value == ",":
                top.arg_index += 1
                top.named_arg = None
                i += 1
                continue
            if (
                top.named_arg is None
                and tok.kind == "IDENT"
                and i + 1 < n
                and tokens[i + 1].value == ":"
                and i > 0
                and tokens[i - 1].value in ("(", ",")
            ):
                top.named_arg = tok.value
                i += 2
                continue

        if tok.kind == "STRING":
            if mode == "all":
                if not tok.value:
                    i += 1
                    continue
                role = "string-literal"
                identifier = _assigned_property_name(tokens, i)
                for f in reversed(frames):
                    if f.kind == "call" and f.call_name:
                        role = f.call_name
                        identifier = identifier or f.named_arg
                        break
                    if f.kind in ("block", "type_decl", "func_decl", "subscript"):
                        break
            else:
                if is_non_ui_string_value(tok.value) or _is_comparison_or_method(tokens, i):
                    i += 1
                    continue
                setter_prop = _assigned_property_name(tokens, i)
                keep = False
                role = "string-literal"
                identifier = None
                if setter_prop and is_ui_named_arg(setter_prop, _UI_SETTER_PROPS, _IGNORED_SWIFT_ARGS):
                    keep = True
                    role = setter_prop
                    identifier = setter_prop
                else:
                    immediate_call: _SwFrame | None = None
                    for f in reversed(frames):
                        if f.kind == "group":
                            continue
                        if f.kind in ("subscript", "list", "block", "type_decl", "func_decl"):
                            break
                        if f.kind == "call":
                            immediate_call = f
                            break
                    if immediate_call and not immediate_call.is_annotation and not immediate_call.is_ignored_call:
                        cname = immediate_call.call_name or "string-literal"
                        narg = immediate_call.named_arg
                        if narg is not None:
                            if is_ui_named_arg(narg, _UI_NAMED_ARGS, _IGNORED_SWIFT_ARGS):
                                keep = True
                                role = cname
                                identifier = narg
                        elif immediate_call.arg_index == 0 and cname in _UI_POSITIONAL_CALLS:
                            keep = True
                            role = cname
                if not keep:
                    i += 1
                    continue

            entries.append(
                source_entry(
                    tok.value,
                    file=file,
                    line=tok.line,
                    column=tok.column,
                    start_offset=tok.start,
                    end_offset=tok.end,
                    role=role,
                    origin=tok.origin,
                    context=build_context(),
                    identifier=identifier,
                    interpolations=tok.interpolations,
                    language="swift",
                )
            )
            i += 1
            continue

        i += 1

    return entries


class SwiftExtractor:
    """Static source text extractor for Swift files."""

    language = "swift"
    extensions = (".swift",)
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ()

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_swift(content, file=file, mode=mode)
