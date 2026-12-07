"""Pure-Python Dart / Flutter static source text extractor."""
from bisect import bisect_right
from dataclasses import dataclass, field
import re

from ..mapping import source_entry

_VALID_MODES = {"ui", "all"}

_DIRECTIVE_KEYWORDS = {"import", "export", "part"}
_CONTROL_CALLS = {"if", "for", "while", "switch", "catch", "assert", "return", "throw"}

_UI_POSITIONAL_CALLS = {
    "Text",
    "SelectableText",
    "AutoSizeText",
}

_UI_NAMED_ARGS = {
    "title",
    "subtitle",
    "label",
    "labelText",
    "hintText",
    "helperText",
    "errorText",
    "counterText",
    "prefixText",
    "suffixText",
    "placeholder",
    "tooltip",
    "message",
    "text",
    "semanticsLabel",
    "semanticLabel",
    "confirmText",
    "cancelText",
    "okText",
    "closeText",
    "doneText",
    "saveText",
    "actionText",
    "caption",
    "heading",
    "emptyText",
    "buttonText",
    "positiveText",
    "negativeText",
    "applicationName",
    "applicationLegalese",
    "hint",
    "increasedValue",
    "decreasedValue",
    "helpText",
    "errorFormatText",
    "errorInvalidText",
    "fieldLabelText",
    "fieldHintText",
    "deleteButtonTooltipMessage",
    "previousPageTitle",
    "searchFieldLabel",
}

_CALL_SPECIFIC_NAMED_ARGS = {
    "showToast": {"msg"},
    "Semantics": {"value"},
}

_NAMESPACE_IGNORED_OWNERS = {
    "Uri",
    "Navigator",
    "Hive",
    "RegExp",
    "DateFormat",
    "NumberFormat",
    "MethodChannel",
    "EventChannel",
    "BasicMessageChannel",
    "Fluttertoast",
    "GoRouter",
}

_IGNORED_CALLS = {
    "print",
    "debugPrint",
    "debugPrintStack",
    "log",
    "assert",
    "Key",
    "ValueKey",
    "ObjectKey",
    "PageStorageKey",
    "GlobalKey",
    "UniqueKey",
    "RegExp",
    "Uri",
    "DateFormat",
    "NumberFormat",
    "MethodChannel",
    "EventChannel",
    "BasicMessageChannel",
    "PlatformException",
    "Exception",
    "Error",
    "ArgumentError",
    "StateError",
    "FormatException",
    "UnimplementedError",
    "UnsupportedError",
    "RangeError",
    "pushNamed",
    "pushReplacementNamed",
    "popAndPushNamed",
    "pushNamedAndRemoveUntil",
    "go",
    "goNamed",
    "box",
    "openBox",
    "child",
    "collection",
    "doc",
    "contains",
    "startsWith",
    "endsWith",
    "indexOf",
    "lastIndexOf",
    "split",
    "join",
    "replaceAll",
    "replaceFirst",
    "matchAsPrefix",
    "firstMatch",
    "allMatches",
}

_IGNORED_NAMED_ARGS = {
    "key",
    "restorationId",
    "restorationScopeId",
    "heroTag",
    "debugLabel",
    "debugMessage",
    "debugTitle",
    "logMessage",
    "package",
    "fontFamily",
    "semanticsIdentifier",
    "routeName",
    "initialRoute",
    "assetName",
}

_UI_NAMED_ARG_SUFFIX_RE = re.compile(
    r"^[a-z][A-Za-z0-9]*[a-z0-9](?:Title|Text|Label|Hint|Message)$",
)

_NON_UI_STRING_METHODS = {
    "isEmpty",
    "isNotEmpty",
    "length",
    "codeUnits",
    "runes",
    "contains",
    "startsWith",
    "endsWith",
    "split",
    "toLowerCase",
    "toUpperCase",
    "indexOf",
    "lastIndexOf",
    "replaceAll",
    "replaceFirst",
    "substring",
    "trim",
    "compareTo",
}

_WRAPPER_NAMED_ARGS = {"child", "children", "body", "builder", "sliver", "slivers"}

_URL_RE = re.compile(r"^(?:https?|wss?|ftp|mailto|tel|file|data):", re.IGNORECASE)
_ROUTE_RE = re.compile(r"^/(?:[A-Za-z0-9_.:-]+(?:/[A-Za-z0-9_.:-]+)*)?$")
_ASSET_PREFIX_RE = re.compile(
    r"^(?:assets/|images/|icons/|fonts/|packages/|\./|\.\./)", re.IGNORECASE,
)
_FILE_EXT_RE = re.compile(
    r"^[^\s]+\.(?:png|jpe?g|gif|webp|svg|ico|json|arb|ya?ml|ttf|otf|woff2?|mp3|wav|ogg|mp4|mov|pdf|xml|html|css|js|dart)$",
    re.IGNORECASE,
)

_SIMPLE_ESCAPES = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "\\": "\\",
    "'": "'",
    '"': '"',
    "$": "$",
}


@dataclass
class _Token:
    kind: str  # "IDENT", "STRING", "NUMBER", "PUNCT", "OP"
    value: str
    start: int
    end: int
    line: int
    column: int
    origin: str = "dart-string"
    interpolations: list[dict] = field(default_factory=list)


@dataclass
class _Frame:
    kind: str  # "call", "group", "subscript", "list", "block", "map", "switch_expr", "type_decl", "func_decl"
    call_name: str | None = None
    full_callee: str | None = None
    arg_index: int = 0
    named_arg: str | None = None
    ternary_depth: int = 0
    is_annotation: bool = False
    is_ui_ignored_call: bool = False
    scope_name: str | None = None
    in_switch_arm_value: bool = False


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch in ("_", "$")


def _is_ident_part(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", "$")


def _is_interp_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_"


def _is_interp_ident_part(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _line_starts(content: str) -> list[int]:
    starts = [0]
    for idx, ch in enumerate(content):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def _pos(starts: list[int], offset: int) -> tuple[int, int]:
    idx = bisect_right(starts, offset)
    return idx, offset - starts[idx - 1] + 1


def _skip_line_comment(content: str, i: int) -> int:
    n = len(content)
    while i < n and content[i] != "\n":
        i += 1
    return i


def _skip_block_comment(content: str, i: int) -> int:
    """Skip a Dart /* ... */ block comment, supporting arbitrary nesting."""
    n = len(content)
    depth = 1
    i += 2
    while i < n and depth > 0:
        if content[i : i + 2] == "/*":
            depth += 1
            i += 2
        elif content[i : i + 2] == "*/":
            depth -= 1
            i += 2
        else:
            i += 1
    return i


def _strip_multiline_leading_line(content: str, j: int) -> int:
    """Apply Dart's rule stripping optional spaces/tabs + newline right after ''' or \"\"\"."""
    n = len(content)
    k = j
    while k < n and content[k] in (" ", "\t"):
        k += 1
    if k < n and content[k] == "\r":
        k += 1
    if k < n and content[k] == "\n":
        return k + 1
    return j


def _decode_escape(content: str, i: int) -> tuple[str, int]:
    """Decode one Dart escape sequence starting after the backslash at index i."""
    n = len(content)
    if i >= n:
        return "\\", i
    ch = content[i]
    if ch in _SIMPLE_ESCAPES:
        return _SIMPLE_ESCAPES[ch], i + 1
    if ch == "x" and i + 2 < n:
        hex_part = content[i + 1 : i + 3]
        if all(c in "0123456789abcdefABCDEF" for c in hex_part):
            return chr(int(hex_part, 16)), i + 3
    if ch == "u":
        if i + 1 < n and content[i + 1] == "{":
            close = content.find("}", i + 2)
            if close != -1 and 1 <= close - (i + 2) <= 6:
                hex_part = content[i + 2 : close]
                if all(c in "0123456789abcdefABCDEF" for c in hex_part):
                    code = int(hex_part, 16)
                    if code <= 0x10FFFF:
                        return chr(code), close + 1
        elif i + 4 < n:
            hex_part = content[i + 1 : i + 5]
            if all(c in "0123456789abcdefABCDEF" for c in hex_part):
                return chr(int(hex_part, 16)), i + 5
    return ch, i + 1


def _scan_braced_interpolation(content: str, brace_idx: int) -> int:
    """Return index right after the matching '}' of a ${...} interpolation."""
    n = len(content)
    depth = 1
    i = brace_idx + 1
    while i < n and depth > 0:
        ch = content[i]
        if ch == "{":
            depth += 1
            i += 1
        elif ch == "}":
            depth -= 1
            i += 1
        elif content[i : i + 2] == "//":
            i = _skip_line_comment(content, i + 2)
        elif content[i : i + 2] == "/*":
            i = _skip_block_comment(content, i)
        elif (
            ch == "r"
            and i + 1 < n
            and content[i + 1] in ("'", '"')
            and (i == brace_idx + 1 or not _is_ident_part(content[i - 1]))
        ):
            _, _, i = _scan_string(content, i)
        elif ch in ("'", '"'):
            _, _, i = _scan_string(content, i)
        else:
            i += 1
    return i


def _consume_triple_quote_end(content: str, j: int, quote_char: str) -> tuple[bool, int, int]:
    """Check for closing ''' or \"\"\", returning (closed, extra_quotes, next_index)."""
    n = len(content)
    if content[j : j + 3] != quote_char * 3:
        return False, 0, j
    qcount = 0
    while j + qcount < n and content[j + qcount] == quote_char and qcount < 6:
        qcount += 1
    if 3 <= qcount <= 5:
        return True, qcount - 3, j + qcount
    return True, 0, j + 3


def _scan_string(content: str, start: int) -> tuple[_Token, list[dict], int]:
    """Scan a single Dart string literal (raw or regular, single or triple-quoted)."""
    n = len(content)
    is_raw = content[start] == "r"
    qstart = start + 1 if is_raw else start
    quote_char = content[qstart]
    is_triple = content[qstart : qstart + 3] == quote_char * 3
    j = qstart + (3 if is_triple else 1)

    if is_triple:
        j = _strip_multiline_leading_line(content, j)

    chars: list[str] = []
    interpolations: list[dict] = []

    if is_raw:
        while j < n:
            if is_triple:
                closed, extra, next_j = _consume_triple_quote_end(content, j, quote_char)
                if closed:
                    if extra:
                        chars.append(quote_char * extra)
                    j = next_j
                    break
            else:
                if content[j] == quote_char:
                    j += 1
                    break
                if content[j] == "\n":
                    break
            chars.append(content[j])
            j += 1
        tok = _Token("STRING", "".join(chars), start, j, 0, 0, origin="dart-raw-string")
        return tok, interpolations, j

    while j < n:
        ch = content[j]
        if is_triple:
            closed, extra, next_j = _consume_triple_quote_end(content, j, quote_char)
            if closed:
                if extra:
                    chars.append(quote_char * extra)
                j = next_j
                break
        else:
            if ch == quote_char:
                j += 1
                break
            if ch == "\n":
                break

        if ch == "\\":
            decoded, j = _decode_escape(content, j + 1)
            chars.append(decoded)
            continue

        if ch == "$" and j + 1 < n:
            nxt = content[j + 1]
            if nxt == "{":
                end_expr = _scan_braced_interpolation(content, j + 1)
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
            if _is_interp_ident_start(nxt):
                k = j + 2
                while k < n and _is_interp_ident_part(content[k]):
                    k += 1
                ident = content[j + 1 : k]
                raw = "$" + ident
                out_start = sum(len(part) for part in chars)
                chars.append(raw)
                interpolations.append(
                    {
                        "raw": raw,
                        "expression": ident,
                        "kind": "identifier",
                        "start": out_start,
                        "end": out_start + len(raw),
                    }
                )
                j = k
                continue

        chars.append(ch)
        j += 1

    origin = "dart-multiline-string" if is_triple else "dart-string"
    tok = _Token("STRING", "".join(chars), start, j, 0, 0, origin=origin, interpolations=interpolations)
    return tok, interpolations, j


def _tokenize_dart(content: str) -> list[_Token]:
    """Tokenize Dart source code and merge adjacent string literals."""
    starts = _line_starts(content)
    n = len(content)
    raw_tokens: list[_Token] = []
    i = 0

    three_char_ops = {"...", "..?", "?..", "===", "!==", "??=", ">>>"}
    two_char_ops = {
        "==",
        "!=",
        "??",
        "=>",
        "?.",
        "..",
        "<=",
        ">=",
        "&&",
        "||",
        "+=",
        "-=",
        "*=",
        "/=",
        "~/",
    }

    while i < n:
        ch = content[i]
        if ch.isspace():
            i += 1
            continue
        if content[i : i + 2] == "//":
            i = _skip_line_comment(content, i + 2)
            continue
        if content[i : i + 2] == "/*":
            i = _skip_block_comment(content, i)
            continue

        line, col = _pos(starts, i)

        if (ch == "r" and i + 1 < n and content[i + 1] in ("'", '"')) or ch in ("'", '"'):
            tok, _, next_i = _scan_string(content, i)
            tok.line = line
            tok.column = col
            raw_tokens.append(tok)
            i = next_i
            continue

        if ch.isdigit():
            k = i
            if content[i : i + 2] in ("0x", "0X"):
                k += 2
                while k < n and (content[k] in "0123456789abcdefABCDEF_"):
                    k += 1
            else:
                while k < n and (content[k].isdigit() or content[k] == "_"):
                    k += 1
                if k + 1 < n and content[k] == "." and content[k + 1].isdigit():
                    k += 1
                    while k < n and (content[k].isdigit() or content[k] == "_"):
                        k += 1
                if k < n and content[k] in ("e", "E"):
                    k += 1
                    if k < n and content[k] in ("+", "-"):
                        k += 1
                    while k < n and (content[k].isdigit() or content[k] == "_"):
                        k += 1
            raw_tokens.append(_Token("NUMBER", content[i:k], i, k, line, col))
            i = k
            continue

        if _is_ident_start(ch):
            k = i + 1
            while k < n and _is_ident_part(content[k]):
                k += 1
            raw_tokens.append(_Token("IDENT", content[i:k], i, k, line, col))
            i = k
            continue

        if content[i : i + 3] in three_char_ops:
            op = content[i : i + 3]
            raw_tokens.append(_Token("OP", op, i, i + 3, line, col))
            i += 3
            continue

        if content[i : i + 2] in two_char_ops:
            op = content[i : i + 2]
            raw_tokens.append(_Token("OP", op, i, i + 2, line, col))
            i += 2
            continue

        kind = "PUNCT" if ch in "()[]{}:;,." else "OP"
        raw_tokens.append(_Token(kind, ch, i, i + 1, line, col))
        i += 1

    merged: list[_Token] = []
    for tok in raw_tokens:
        if tok.kind == "STRING" and merged and merged[-1].kind == "STRING":
            prev = merged[-1]
            prefix_len = len(prev.value)
            shifted = [
                {
                    **interp,
                    "start": interp["start"] + prefix_len,
                    "end": interp["end"] + prefix_len,
                }
                for interp in tok.interpolations
            ]
            prev.value = prev.value + tok.value
            prev.end = tok.end
            prev.origin = "dart-adjacent-string"
            prev.interpolations.extend(shifted)
        else:
            merged.append(tok)
    return merged


def _skip_generic_args_backwards(tokens: list[_Token], idx: int) -> int:
    """If tokens[idx] is a closing '>' of type args, return index before '<'; else idx."""
    if idx < 0 or tokens[idx].value != ">":
        return idx
    depth = 1
    j = idx - 1
    allowed_punct = {",", ".", "?", "(", ")"}
    while j >= 0 and depth > 0:
        val = tokens[j].value
        if val == ">":
            depth += 1
        elif val == "<":
            depth -= 1
            if depth == 0:
                if j > 0 and tokens[j - 1].kind == "IDENT":
                    return j - 1
                return idx
        elif tokens[j].kind != "IDENT" and val not in allowed_punct:
            return idx
        j -= 1
    return idx


def _match_open_paren(tokens: list[_Token], close_idx: int) -> int:
    """Given tokens[close_idx] == ')', return index of matching '(' or -1."""
    depth = 1
    p = close_idx - 1
    while p >= 0 and depth > 0:
        if tokens[p].value == ")":
            depth += 1
        elif tokens[p].value == "(":
            depth -= 1
        p -= 1
    return p + 1 if depth == 0 else -1


def _extract_callee(tokens: list[_Token], paren_idx: int) -> tuple[str | None, str | None, bool]:
    """Return (call_name, full_callee, is_annotation) for '(' at paren_idx."""
    idx = _skip_generic_args_backwards(tokens, paren_idx - 1)
    if idx < 0 or tokens[idx].kind != "IDENT":
        return None, None, False

    parts = [tokens[idx].value]
    j = idx - 1
    while j >= 1 and tokens[j].value in (".", "?.") and tokens[j - 1].kind == "IDENT":
        parts.append(tokens[j - 1].value)
        j -= 2
    is_annotation = j >= 0 and tokens[j].value == "@"
    parts.reverse()

    full_callee = ".".join(parts)
    if (
        len(parts) == 2
        and parts[0][0].isupper()
        and parts[0] not in _NAMESPACE_IGNORED_OWNERS
        and parts[1] not in _IGNORED_CALLS
    ):
        call_name = full_callee
    else:
        call_name = parts[-1]
    return call_name, full_callee, is_annotation


def _is_non_ui_string_value(text: str) -> bool:
    if not text.strip():
        return True
    stripped = text.strip()
    if _URL_RE.match(stripped):
        return True
    if _ASSET_PREFIX_RE.match(stripped):
        return True
    if _FILE_EXT_RE.match(stripped):
        return True
    if _ROUTE_RE.match(stripped):
        return True
    return False


def _is_comparison_or_property_check(tokens: list[_Token], idx: int) -> bool:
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


def _is_ignored_call(call_name: str | None, full_callee: str | None) -> bool:
    if not call_name:
        return False
    if call_name in _IGNORED_CALLS or call_name in _CONTROL_CALLS:
        return True
    if call_name.endswith(("Exception", "Error")):
        return True
    if full_callee:
        parts = full_callee.split(".")
        if parts[0] in _NAMESPACE_IGNORED_OWNERS or parts[-1] in _IGNORED_CALLS:
            return True
        if any(part in {"debugPrint", "logger", "developer", "Hive"} for part in parts):
            return True
    return False


def _is_switch_expression_brace(tokens: list[_Token], brace_idx: int, frames: list[_Frame]) -> bool:
    if brace_idx < 3 or tokens[brace_idx - 1].value != ")":
        return False
    open_paren = _match_open_paren(tokens, brace_idx - 1)
    if open_paren < 1:
        return False
    if tokens[open_paren - 1].kind != "IDENT" or tokens[open_paren - 1].value != "switch":
        return False
    prev = tokens[open_paren - 2] if open_paren >= 2 else None
    if prev is not None and prev.value in ("return", "=", "=>", "(", "[", ",", "?", "??"):
        return True
    if frames and frames[-1].kind in ("call", "list", "map", "group", "switch_expr"):
        return True
    return False


def _looks_like_block_brace(tokens: list[_Token], brace_idx: int) -> bool:
    """Distinguish Dart code block '{' from a map/set literal '{'."""
    if brace_idx == 0:
        return True
    prev = tokens[brace_idx - 1]
    if prev.value in (")", "=>", "else", "try", "finally", "do"):
        return True
    if prev.kind == "IDENT":
        return True
    if prev.value == ">" and _skip_generic_args_backwards(tokens, brace_idx - 1) != brace_idx - 1:
        return False
    if prev.value in (";", "{", "}"):
        return True
    return False


def _find_declaration_scope(tokens: list[_Token], brace_idx: int) -> tuple[str, str] | None:
    """Detect enclosing class/mixin/enum/extension or method name before '{'."""
    j = brace_idx - 1
    while j >= 0 and tokens[j].kind == "IDENT" and tokens[j].value in ("async", "sync"):
        j -= 1
    if j >= 0 and tokens[j].value == "*":
        j -= 1

    # Walk backwards over class/mixin/enum/extension header outside parentheses.
    k = brace_idx - 1
    paren_depth = 0
    while k >= 0 and tokens[k].value not in (";", "{", "}"):
        val = tokens[k].value
        if val == ")":
            paren_depth += 1
        elif val == "(":
            paren_depth = max(0, paren_depth - 1)
        elif paren_depth == 0 and tokens[k].kind == "IDENT" and val in ("class", "mixin", "enum", "extension"):
            if k + 1 < brace_idx and tokens[k + 1].kind == "IDENT" and tokens[k + 1].value != "on":
                return ("type_decl", tokens[k + 1].value)
            if val == "extension" and k + 1 < brace_idx and tokens[k + 1].value == "on":
                return ("type_decl", "extension")
        k -= 1

    # Detect method / function body `name(...) {` or `get name {`.
    if j >= 0 and tokens[j].value == ")":
        open_paren = _match_open_paren(tokens, j)
        name_idx = _skip_generic_args_backwards(tokens, open_paren - 1)
        if name_idx >= 0 and tokens[name_idx].kind == "IDENT":
            if tokens[name_idx].value not in _CONTROL_CALLS and (name_idx == 0 or tokens[name_idx - 1].value != "."):
                return ("func_decl", tokens[name_idx].value)
    elif j >= 1 and tokens[j].kind == "IDENT" and tokens[j - 1].value == "get":
        return ("func_decl", tokens[j].value)
    return None


def _build_context(frames: list[_Frame], arrow_func: str | None) -> list[str]:
    ctx: list[str] = []
    for frame in frames:
        if frame.kind in ("type_decl", "func_decl") and frame.scope_name:
            ctx.append(frame.scope_name)
        elif frame.kind == "call":
            if frame.call_name and frame.call_name not in ("of",):
                ctx.append(frame.call_name)
            if frame.named_arg and frame.named_arg not in _WRAPPER_NAMED_ARGS:
                ctx.append(frame.named_arg)
    if arrow_func and arrow_func not in ctx:
        ctx.append(arrow_func)
    return ctx


def _evaluate_ui_inclusion(
    tokens: list[_Token],
    tok_idx: int,
    frames: list[_Frame],
) -> tuple[bool, str, str | None]:
    """Decide whether a string token is Flutter UI text, returning (keep, role, identifier)."""
    tok = tokens[tok_idx]
    if _is_non_ui_string_value(tok.value):
        return False, "string-literal", None
    if _is_comparison_or_property_check(tokens, tok_idx):
        return False, "string-literal", None

    immediate_call: _Frame | None = None
    in_block = False
    for frame in reversed(frames):
        if frame.kind == "group":
            continue
        if frame.kind == "switch_expr":
            if not frame.in_switch_arm_value:
                return False, "string-literal", None
            continue
        if frame.kind in ("subscript", "map", "list"):
            return False, "string-literal", None
        if frame.kind == "block":
            in_block = True
            continue
        if frame.kind in ("type_decl", "func_decl"):
            return False, "string-literal", None
        if frame.kind == "call":
            immediate_call = frame
            break

    if immediate_call is None:
        return False, "string-literal", None
    if immediate_call.is_annotation or immediate_call.is_ui_ignored_call:
        return False, "string-literal", None

    call_name = immediate_call.call_name or "string-literal"
    named_arg = immediate_call.named_arg

    if in_block:
        if named_arg == "validator":
            prev_tok = tokens[tok_idx - 1] if tok_idx > 0 else None
            if prev_tok and prev_tok.value in ("return", "?", ":", "=>"):
                return True, call_name, named_arg
        return False, call_name, named_arg

    if named_arg is not None:
        if named_arg in _IGNORED_NAMED_ARGS:
            return False, call_name, named_arg
        if named_arg == "validator":
            return True, call_name, named_arg
        if named_arg in _UI_NAMED_ARGS or _UI_NAMED_ARG_SUFFIX_RE.match(named_arg):
            return True, call_name, named_arg
        allowed_specific = _CALL_SPECIFIC_NAMED_ARGS.get(call_name)
        if allowed_specific and named_arg in allowed_specific:
            return True, call_name, named_arg
        return False, call_name, named_arg

    if immediate_call.arg_index == 0 and call_name in _UI_POSITIONAL_CALLS:
        return True, call_name, None
    return False, call_name, None


def _all_mode_role_and_id(frames: list[_Frame]) -> tuple[str, str | None]:
    for frame in reversed(frames):
        if frame.kind == "call" and frame.call_name:
            return frame.call_name, frame.named_arg
        if frame.kind in ("subscript", "map", "list", "block", "type_decl", "func_decl"):
            return "string-literal", None
    return "string-literal", None


def extract_dart(content: str, *, file: str = "<memory>", mode: str = "ui") -> list[dict]:
    """Extract mapped text entries from Dart source content."""
    if mode not in _VALID_MODES:
        raise ValueError(f"mode must be one of {sorted(_VALID_MODES)}, got {mode!r}")

    tokens = _tokenize_dart(content)
    frames: list[_Frame] = []
    entries: list[dict] = []

    in_directive = False
    arrow_func: str | None = None
    arrow_depth: int | None = None
    n = len(tokens)
    i = 0

    while i < n:
        tok = tokens[i]

        if not frames and tok.kind == "IDENT" and tok.value in _DIRECTIVE_KEYWORDS:
            if i + 1 < n and (tokens[i + 1].kind == "STRING" or (tok.value == "part" and tokens[i + 1].value == "of")):
                in_directive = True
                i += 1
                continue

        if in_directive:
            if tok.value == ";":
                in_directive = False
            i += 1
            continue

        if tok.value == "(":
            call_name, full_callee, is_ann = _extract_callee(tokens, i)
            if call_name is not None:
                frames.append(
                    _Frame(
                        kind="call",
                        call_name=call_name,
                        full_callee=full_callee,
                        is_annotation=is_ann,
                        is_ui_ignored_call=_is_ignored_call(call_name, full_callee),
                    )
                )
            else:
                frames.append(_Frame(kind="group"))
            i += 1
            continue

        if tok.value == "[":
            prev = tokens[i - 1] if i > 0 else None
            is_subscript = prev is not None and (
                prev.kind in ("IDENT", "STRING") or prev.value in (")", "]")
            )
            frames.append(_Frame(kind="subscript" if is_subscript else "list"))
            i += 1
            continue

        if tok.value == "{":
            if _is_switch_expression_brace(tokens, i, frames):
                frames.append(_Frame(kind="switch_expr"))
            else:
                decl = _find_declaration_scope(tokens, i)
                if decl is not None:
                    frames.append(_Frame(kind=decl[0], scope_name=decl[1]))
                elif _looks_like_block_brace(tokens, i):
                    frames.append(_Frame(kind="block"))
                else:
                    frames.append(_Frame(kind="map"))
            i += 1
            continue

        if tok.value in (")", "]", "}"):
            if frames:
                frames.pop()
            if tok.value == "}" and arrow_depth is not None and len(frames) < arrow_depth:
                arrow_func = None
                arrow_depth = None
            i += 1
            continue

        if tok.value == ";":
            if arrow_depth is not None and len(frames) == arrow_depth:
                arrow_func = None
                arrow_depth = None
            i += 1
            continue

        if tok.value == "=>":
            if frames and frames[-1].kind == "switch_expr":
                frames[-1].in_switch_arm_value = True
            else:
                sig_end = i - 1
                if sig_end >= 0 and tokens[sig_end].kind == "IDENT" and tokens[sig_end].value in ("async", "sync"):
                    sig_end -= 1
                if sig_end >= 0 and tokens[sig_end].value == ")":
                    open_paren = _match_open_paren(tokens, sig_end)
                    name_idx = _skip_generic_args_backwards(tokens, open_paren - 1)
                    if name_idx >= 0 and tokens[name_idx].kind == "IDENT":
                        arrow_func = tokens[name_idx].value
                        arrow_depth = len(frames)
                elif sig_end >= 1 and tokens[sig_end].kind == "IDENT" and tokens[sig_end - 1].value == "get":
                    arrow_func = tokens[sig_end].value
                    arrow_depth = len(frames)
            i += 1
            continue

        if frames and frames[-1].kind == "switch_expr" and tok.value == ",":
            frames[-1].in_switch_arm_value = False
            i += 1
            continue

        if frames and frames[-1].kind == "call":
            top = frames[-1]
            if tok.value == ",":
                top.arg_index += 1
                top.named_arg = None
                top.ternary_depth = 0
                i += 1
                continue
            if tok.value == "?":
                top.ternary_depth += 1
                i += 1
                continue
            if tok.value == ":" and top.ternary_depth > 0:
                top.ternary_depth -= 1
                i += 1
                continue
            if (
                top.named_arg is None
                and top.ternary_depth == 0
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
            if mode == "ui":
                keep, role, identifier = _evaluate_ui_inclusion(tokens, i, frames)
                if not keep:
                    i += 1
                    continue
            else:
                if not tok.value:
                    i += 1
                    continue
                role, identifier = _all_mode_role_and_id(frames)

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
                    context=_build_context(frames, arrow_func),
                    identifier=identifier,
                    interpolations=tok.interpolations,
                )
            )
            i += 1
            continue

        i += 1

    return entries


class DartExtractor:
    """Static source text extractor for Dart and Flutter files."""

    language = "dart"
    extensions = (".dart",)
    default_exclude_dirs = (
        ".dart_tool",
        "build",
        ".git",
        ".idea",
        ".symlinks",
        ".pub-cache",
        "ephemeral",
        "Pods",
        ".gradle",
    )
    default_exclude_globs = (
        "*.g.dart",
        "*.freezed.dart",
        "*.gr.dart",
        "*.mocks.dart",
    )

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_dart(content, file=file, mode=mode)
