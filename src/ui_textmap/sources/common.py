"""Shared utilities, exclusions, and filters for static source text extractors."""
from bisect import bisect_right
import re

VALID_MODES = {"ui", "all"}

DEFAULT_EXCLUDE_DIRS = (
    "node_modules",
    ".next",
    "dist",
    "build",
    ".venv",
    "__pycache__",
    ".dart_tool",
    ".gradle",
    "Pods",
    "DerivedData",
    "target",
    ".git",
    ".idea",
    ".symlinks",
    ".pub-cache",
    "ephemeral",
)

CAMEL_UI_SUFFIX_RE = re.compile(
    r"^[a-z][A-Za-z0-9]*[a-z0-9](?:Title|Text|Label|Hint|Message)$",
)
SNAKE_UI_SUFFIX_RE = re.compile(
    r"^[a-z][a-z0-9_]*_(?:title|text|label|hint|message)$",
)
KEBAB_UI_SUFFIX_RE = re.compile(
    r"^[a-z][a-z0-9-]*-(?:title|text|label|hint|message)$",
)
DEV_ARG_RE = re.compile(r"^(?:debug|log)(?:[A-Z_-]|$)")

URL_RE = re.compile(r"^(?:https?|wss?|ftp|mailto|tel|file|data):", re.IGNORECASE)
ROUTE_RE = re.compile(r"^/(?:[A-Za-z0-9_.:-]+(?:/[A-Za-z0-9_.:-]+)*)?$")
ASSET_PREFIX_RE = re.compile(
    r"^(?:assets/|images/|icons/|fonts/|packages/|static/|public/|\./|\.\./)",
    re.IGNORECASE,
)
FILE_EXT_RE = re.compile(
    r"^[^\s]+\.(?:png|jpe?g|gif|webp|svg|ico|json|arb|ya?ml|ttf|otf|woff2?|mp3|wav|ogg|mp4|mov|pdf|xml|html?|css|scss|less|js|jsx|ts|tsx|vue|svelte|dart|kt|kts|swift|py)$",
    re.IGNORECASE,
)
DATE_FORMAT_RE = re.compile(
    r"^(?:(?:yyyy|yy|MM|dd|HH|hh|mm|ss|SSS)(?:[-/:.T\s]+(?:yyyy|yy|MM?|dd?|HH?|hh?|mm?|ss?|SSS|a|z|Z)){1,5})$",
)
STRFTIME_ONLY_RE = re.compile(
    r"^(?:%[YmdHMSIpAaBbhjUWwxXZS](?:[-/:.\s]*%[YmdHMSIpAaBbhjUWwxXZS])*)$",
)


def skip_line_comment(content: str, i: int) -> int:
    """Advance index past a single-line comment up to newline."""
    n = len(content)
    while i < n and content[i] != "\n":
        i += 1
    return i


def skip_block_comment(content: str, i: int, *, nested: bool = False) -> int:
    """Skip a /* ... */ block comment starting at index i."""
    n = len(content)
    depth = 1
    i += 2
    while i < n and depth > 0:
        if nested and content[i : i + 2] == "/*":
            depth += 1
            i += 2
        elif content[i : i + 2] == "*/":
            depth -= 1
            i += 2
        else:
            i += 1
    return i

COMMON_IGNORED_UI_ARGS = {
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


def validate_mode(mode: str) -> None:
    """Validate extraction mode ('ui' or 'all')."""
    if mode not in VALID_MODES:
        raise ValueError(f"mode must be one of {sorted(VALID_MODES)}, got {mode!r}")


def line_starts(content: str) -> list[int]:
    """Return 0-based start offset of each line in content."""
    starts = [0]
    for idx, ch in enumerate(content):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def offset_to_line_col(starts: list[int], offset: int) -> tuple[int, int]:
    """Convert a 0-based character offset to 1-based (line, column)."""
    idx = bisect_right(starts, offset)
    return idx, offset - starts[idx - 1] + 1


def is_ui_named_arg(
    name: str,
    exact_names: set[str] | frozenset[str],
    ignored_names: set[str] | frozenset[str] = COMMON_IGNORED_UI_ARGS,
) -> bool:
    """Return True if a named argument/attribute represents UI text."""
    if not name or name in ignored_names or DEV_ARG_RE.match(name):
        return False
    if name in exact_names:
        return True
    return bool(
        CAMEL_UI_SUFFIX_RE.match(name)
        or SNAKE_UI_SUFFIX_RE.match(name)
        or KEBAB_UI_SUFFIX_RE.match(name)
    )


def is_non_ui_string_value(text: str, *, allow_slash_only: bool = False) -> bool:
    """Return True for technical non-UI strings (whitespace, URLs, paths, routes, format keys)."""
    if not text.strip():
        return True
    stripped = text.strip()
    if URL_RE.match(stripped):
        return True
    if ASSET_PREFIX_RE.match(stripped):
        return True
    if FILE_EXT_RE.match(stripped):
        return True
    if not allow_slash_only and ROUTE_RE.match(stripped):
        return True
    if DATE_FORMAT_RE.match(stripped) or STRFTIME_ONLY_RE.match(stripped):
        return True
    return False


def is_pure_format_placeholder(text: str) -> bool:
    """Return True if text contains only format/interpolation tokens without visible prose."""
    stripped = text.strip()
    if not stripped:
        return True
    if re.fullmatch(r"(?:\$\{[^}]+\}|\$[A-Za-z_]\w*|%(?:\d+\$)?[-#+ 0,(]*\d*(?:\.\d+)?[bBhHsScCdoxXeEfgGaAtT]|\{\s*\d*\s*\}|\{\{[^}]+\}\}|\s)+", stripped):
        return True
    return False
