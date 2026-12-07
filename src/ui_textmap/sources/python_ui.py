"""Pure-Python UI source text extractor using stdlib `ast` and `tokenize`."""
import ast
import io
import tokenize

from ..mapping import source_entry
from .common import (
    COMMON_IGNORED_UI_ARGS,
    DEFAULT_EXCLUDE_DIRS,
    is_non_ui_string_value,
    is_ui_named_arg,
    validate_mode,
)

_UI_CALL_ARG_INDICES = {
    "QLabel": {0},
    "QPushButton": {0},
    "QCheckBox": {0},
    "QRadioButton": {0},
    "QAction": {0},
    "QGroupBox": {0},
    "QMenu": {0},
    "QToolButton": {0},
    "setText": {0},
    "setWindowTitle": {0},
    "setPlaceholderText": {0},
    "setToolTip": {0},
    "setStatusTip": {0},
    "setTitle": {0},
    "setInformativeText": {0},
    "addTab": {1},
    "information": {1, 2},
    "warning": {1, 2},
    "critical": {1, 2},
    "question": {1, 2},
    "about": {1, 2},
    "showinfo": {0, 1},
    "showwarning": {0, 1},
    "showerror": {0, 1},
    "askyesno": {0, 1},
    "askokcancel": {0, 1},
    "CTkLabel": {0},
    "CTkButton": {0},
    "Text": {0},
    "st.title": {0},
    "st.header": {0},
    "st.subheader": {0},
    "st.button": {0},
    "st.text_input": {0},
    "st.text": {0},
    "st.success": {0},
    "st.error": {0},
    "st.warning": {0},
    "st.info": {0},
}

_UI_KEYWORD_ARGS = {
    "text",
    "label",
    "title",
    "placeholder",
    "placeholder_text",
    "tooltip",
    "tool_tip",
    "subtitle",
    "message",
    "hint",
    "caption",
    "help_text",
    "label_text",
    "hint_text",
    "error_text",
    "confirm_text",
    "cancel_text",
}

_UI_SETTER_ATTRS = {"text", "title", "placeholder", "tooltip", "tool_tip"}

_IGNORED_PYTHON_ARGS = COMMON_IGNORED_UI_ARGS | {
    "description",
    "help",
    "metavar",
    "dest",
    "action",
    "encoding",
    "mode",
    "sep",
    "end",
    "format",
    "pattern",
}

_IGNORED_CALLS = {
    "print",
    "input",
    "open",
    "compile",
    "warn",
    "ArgumentParser",
    "add_argument",
    "add_parser",
    "Path",
    "PurePosixPath",
    "getenv",
    "startswith",
    "endswith",
    "split",
    "join",
    "replace",
    "format",
    "match",
    "search",
    "findall",
    "finditer",
    "sub",
    "__import__",
}

_IGNORED_OWNERS = {"logging", "logger", "log", "warnings", "re", "os", "sys", "subprocess", "json"}

_SIMPLE_ESCAPES = {
    "\\": "\\",
    "'": "'",
    '"': '"',
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
}


class _OffsetMapper:
    """Map Python AST (1-based line, UTF-8 byte column) to 0-based char offsets & 1-based char columns."""

    def __init__(self, content: str) -> None:
        self._lines = content.splitlines(keepends=True)
        self._line_starts: list[int] = []
        pos = 0
        for line_text in self._lines:
            self._line_starts.append(pos)
            pos += len(line_text)
        self._line_starts.append(pos)

    def to_char_offset_and_col(self, lineno: int, byte_col: int) -> tuple[int, int]:
        if lineno <= 0 or lineno > len(self._lines):
            total = self._line_starts[-1]
            return total, 1
        line_text = self._lines[lineno - 1]
        prefix = line_text.encode("utf-8")[:byte_col].decode("utf-8", errors="replace")
        char_col = len(prefix)
        return self._line_starts[lineno - 1] + char_col, char_col + 1


def _decode_python_escape(src: str, i: int) -> tuple[str, int]:
    n = len(src)
    if i >= n:
        return "\\", i
    ch = src[i]
    if ch == "\n":
        return "", i + 1
    if ch == "\r":
        return ("", i + 2) if i + 1 < n and src[i + 1] == "\n" else ("", i + 1)
    if ch in _SIMPLE_ESCAPES:
        return _SIMPLE_ESCAPES[ch], i + 1
    if ch in ("0", "1", "2", "3", "4", "5", "6", "7"):
        k = i
        while k < min(n, i + 3) and src[k] in "01234567":
            k += 1
        return chr(int(src[i:k], 8)), k
    if ch == "x" and i + 2 < n:
        hx = src[i + 1 : i + 3]
        if all(c in "0123456789abcdefABCDEF" for c in hx):
            return chr(int(hx, 16)), i + 3
    if ch == "u" and i + 4 < n:
        hx = src[i + 1 : i + 5]
        if all(c in "0123456789abcdefABCDEF" for c in hx):
            return chr(int(hx, 16)), i + 5
    if ch == "U" and i + 8 < n:
        hx = src[i + 1 : i + 9]
        if all(c in "0123456789abcdefABCDEF" for c in hx):
            code = int(hx, 16)
            if code <= 0x10FFFF:
                return chr(code), i + 9
    return "\\" + ch, i + 1


def _scan_fstring_expr(src: str, brace_idx: int) -> int:
    n = len(src)
    depth = 1
    i = brace_idx + 1
    while i < n and depth > 0:
        ch = src[i]
        if ch in ("'", '"'):
            q = src[i : i + 3] if src[i : i + 3] == ch * 3 else ch
            i += len(q)
            while i < n:
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i : i + len(q)] == q:
                    i += len(q)
                    break
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return i


def _strip_fstring_format_spec(inner: str) -> str:
    """Return f-string expression without top-level !conv or :format_spec."""
    paren = bracket = brace = 0
    in_quote: str | None = None
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if in_quote:
            if ch == "\\":
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = ch
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
        elif ch == "{":
            brace += 1
        elif ch == "}":
            brace = max(0, brace - 1)
        elif paren == bracket == brace == 0:
            if ch == ":" or (ch == "!" and (i + 1 >= n or inner[i + 1] != "=")):
                return inner[:i].strip()
        i += 1
    return inner.strip()


def _extract_fstring_text_and_interps(raw_source: str) -> tuple[str, list[dict]]:
    """Decode one or more concatenated Python string/f-string tokens and track `{expr}` spans."""
    chars: list[str] = []
    interpolations: list[dict] = []

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(raw_source).readline))
    except tokenize.TokenError:
        return raw_source, []

    # Check if Python 3.12+ PEP 701 FSTRING tokens are used; reconstruct uniformly via raw token spans.
    # For universal Python 3.10-3.13 support, scan each top-level string literal segment directly from raw_source.
    _ = tokens
    n = len(raw_source)
    i = 0
    while i < n:
        if raw_source[i].isspace():
            i += 1
            continue
        if raw_source[i] == "#":
            while i < n and raw_source[i] != "\n":
                i += 1
            continue

        p = i
        while p < n and raw_source[p] in "fFrRuUbB":
            p += 1
        if p >= n or raw_source[p] not in ("'", '"'):
            i += 1
            continue
        prefix = raw_source[i:p].lower()
        is_f = "f" in prefix
        is_raw = "r" in prefix
        qchar = raw_source[p]
        quote = qchar * 3 if raw_source[p : p + 3] == qchar * 3 else qchar
        j = p + len(quote)

        while j < n:
            if raw_source[j : j + len(quote)] == quote:
                j += len(quote)
                break
            ch = raw_source[j]
            if ch == "\\" and not is_raw:
                dec, j = _decode_python_escape(raw_source, j + 1)
                chars.append(dec)
                continue
            if is_f and ch == "{":
                if j + 1 < n and raw_source[j + 1] == "{":
                    chars.append("{")
                    j += 2
                    continue
                end_expr = _scan_fstring_expr(raw_source, j)
                raw = raw_source[j:end_expr]
                inner = raw_source[j + 1 : end_expr - 1] if end_expr > j + 1 and raw_source[end_expr - 1] == "}" else raw_source[j + 1 : end_expr]
                # Strip optional top-level conversion (!r/!s/!a) and format spec (:...) for expression label.
                expr = _strip_fstring_format_spec(inner)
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
            if is_f and ch == "}" and j + 1 < n and raw_source[j + 1] == "}":
                chars.append("}")
                j += 2
                continue
            chars.append(ch)
            j += 1
        i = j

    return "".join(chars), interpolations


def _call_name_parts(func_node: ast.AST) -> tuple[str, str]:
    parts: list[str] = []
    cur = func_node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    parts.reverse()
    if not parts:
        return "call", "call"
    return parts[-1], ".".join(parts)


def _is_ignored_python_call(short_name: str, full_name: str) -> bool:
    if short_name in _IGNORED_CALLS or short_name.endswith(("Error", "Exception")):
        return True
    parts = full_name.split(".")
    if parts[0] in _IGNORED_OWNERS or parts[-1] in _IGNORED_CALLS:
        return True
    return False


def _collect_docstring_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                val = node.body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    ids.add(id(val))
                elif isinstance(val, ast.JoinedStr):
                    ids.add(id(val))
    return ids


def extract_python(content: str, *, file: str = "<memory>", mode: str = "ui") -> list[dict]:
    """Extract mapped text entries from Python source content using `ast` and `tokenize`."""
    validate_mode(mode)
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []

    mapper = _OffsetMapper(content)
    docstring_ids = _collect_docstring_ids(tree)
    entries: list[dict] = []
    scope_stack: list[str] = []

    def emit_node(
        node: ast.AST,
        text: str,
        *,
        role: str,
        origin: str,
        context: list[str],
        identifier: str | None = None,
        interpolations: list[dict] | None = None,
    ) -> None:
        if node.lineno is None or node.col_offset is None or node.end_lineno is None or node.end_col_offset is None:
            return
        start_off, col = mapper.to_char_offset_and_col(node.lineno, node.col_offset)
        end_off, _ = mapper.to_char_offset_and_col(node.end_lineno, node.end_col_offset)
        entries.append(
            source_entry(
                text,
                file=file,
                line=node.lineno,
                column=col,
                start_offset=start_off,
                end_offset=end_off,
                role=role,
                origin=origin,
                context=context,
                identifier=identifier,
                interpolations=interpolations,
                language="python",
            )
        )

    def string_payload(node: ast.AST) -> tuple[str, str, list[dict]] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value, "python-string", []
        if isinstance(node, ast.JoinedStr):
            if node.lineno is None or node.col_offset is None or node.end_lineno is None or node.end_col_offset is None:
                return None
            start_off, _ = mapper.to_char_offset_and_col(node.lineno, node.col_offset)
            end_off, _ = mapper.to_char_offset_and_col(node.end_lineno, node.end_col_offset)
            raw_src = content[start_off:end_off]
            decoded, interps = _extract_fstring_text_and_interps(raw_src)
            return decoded, "python-fstring", interps
        return None

    def walk_expr(
        node: ast.AST,
        *,
        call_ctx: tuple[str, str, int | None, str | None, bool] | None = None,
        setter_attr: str | None = None,
        in_comparison: bool = False,
        in_subscript: bool = False,
    ) -> None:
        if isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            if id(node) in docstring_ids and mode == "ui":
                return
            payload = string_payload(node)
            if payload is None:
                return
            text, origin, interps = payload
            if mode == "all":
                if not text:
                    return
                role = call_ctx[0] if call_ctx else (setter_attr or "string-literal")
                identifier = call_ctx[3] if call_ctx and call_ctx[3] else setter_attr
                emit_node(node, text, role=role, origin=origin, context=list(scope_stack), identifier=identifier, interpolations=interps)
                return

            if is_non_ui_string_value(text) or in_comparison or in_subscript:
                return
            if setter_attr and is_ui_named_arg(setter_attr, _UI_SETTER_ATTRS, _IGNORED_PYTHON_ARGS):
                emit_node(node, text, role=setter_attr, origin=origin, context=[*scope_stack, setter_attr], identifier=setter_attr, interpolations=interps)
                return
            if call_ctx is not None:
                short_name, full_name, arg_idx, kw_name, ignored = call_ctx
                if ignored:
                    return
                if kw_name is not None:
                    if is_ui_named_arg(kw_name, _UI_KEYWORD_ARGS, _IGNORED_PYTHON_ARGS):
                        emit_node(node, text, role=short_name, origin=origin, context=[*scope_stack, kw_name], identifier=kw_name, interpolations=interps)
                    return
                allowed = _UI_CALL_ARG_INDICES.get(full_name) or _UI_CALL_ARG_INDICES.get(short_name)
                if allowed and arg_idx in allowed:
                    emit_node(node, text, role=short_name, origin=origin, context=list(scope_stack), identifier=None, interpolations=interps)
            return

        if isinstance(node, ast.Call):
            short_name, full_name = _call_name_parts(node.func)
            ignored = _is_ignored_python_call(short_name, full_name)
            # Visit receiver if it's a complex expression (not simple attribute chain).
            if not isinstance(node.func, (ast.Name, ast.Attribute)):
                walk_expr(node.func)
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Constant):
                if mode == "all":
                    walk_expr(node.func.value)
            elif isinstance(node.func, ast.Attribute):
                walk_expr(node.func.value)

            scope_stack.append(short_name)
            try:
                for idx, arg in enumerate(node.args):
                    walk_expr(arg, call_ctx=(short_name, full_name, idx, None, ignored), in_comparison=in_comparison)
                for kw in node.keywords:
                    walk_expr(kw.value, call_ctx=(short_name, full_name, None, kw.arg, ignored), in_comparison=in_comparison)
            finally:
                scope_stack.pop()
            return

        if isinstance(node, ast.IfExp):
            walk_expr(node.test, in_comparison=True)
            walk_expr(node.body, call_ctx=call_ctx, setter_attr=setter_attr, in_comparison=in_comparison)
            walk_expr(node.orelse, call_ctx=call_ctx, setter_attr=setter_attr, in_comparison=in_comparison)
            return

        if isinstance(node, ast.Compare):
            walk_expr(node.left, in_comparison=True)
            for comp in node.comparators:
                walk_expr(comp, in_comparison=True)
            return

        if isinstance(node, ast.Subscript):
            walk_expr(node.value)
            walk_expr(node.slice, in_subscript=True)
            return

        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            walk_expr(node.left, call_ctx=call_ctx, setter_attr=setter_attr, in_comparison=in_comparison)
            walk_expr(node.right, call_ctx=call_ctx, setter_attr=setter_attr, in_comparison=in_comparison)
            return

        for child in ast.iter_child_nodes(node):
            walk_expr(child)

    def walk_stmt(stmt: ast.AST) -> None:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            return
        if isinstance(stmt, ast.ClassDef):
            scope_stack.append(stmt.name)
            try:
                for b in stmt.body:
                    walk_stmt(b)
            finally:
                scope_stack.pop()
            return
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope_stack.append(stmt.name)
            try:
                for b in stmt.body:
                    walk_stmt(b)
            finally:
                scope_stack.pop()
            return
        if isinstance(stmt, ast.Assign):
            setter = stmt.targets[0].attr if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Attribute) else None
            walk_expr(stmt.value, setter_attr=setter)
            return
        if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            setter = stmt.target.attr if isinstance(stmt.target, ast.Attribute) else None
            walk_expr(stmt.value, setter_attr=setter)
            return
        if isinstance(stmt, ast.Expr):
            walk_expr(stmt.value)
            return
        for child in ast.iter_child_nodes(stmt):
            if isinstance(child, ast.stmt):
                walk_stmt(child)
            elif isinstance(child, ast.expr):
                walk_expr(child)

    for top_stmt in tree.body:
        walk_stmt(top_stmt)

    return entries


class PythonExtractor:
    """Static source text extractor for Python files."""

    language = "python"
    extensions = (".py",)
    default_exclude_dirs = DEFAULT_EXCLUDE_DIRS
    default_exclude_globs = ()

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        return extract_python(content, file=file, mode=mode)
