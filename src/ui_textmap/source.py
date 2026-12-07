"""Static source-code scanning facade over language extractors."""
from collections.abc import Iterable
import os
from pathlib import Path, PurePosixPath
import re

from .mapping import snapshot
from .sources import (
    SourceExtractor,
    get_extractor,
    registered_extractors,
    require_extractor,
    require_extractor_by_language,
)
from .sources.common import DEFAULT_EXCLUDE_DIRS, validate_mode


def _normalize_globs(patterns) -> tuple[str, ...]:
    if patterns is None:
        return ()
    if isinstance(patterns, str):
        return (patterns,)
    return tuple(str(p) for p in patterns)


def _normalize_glob_pattern(pattern: str) -> str:
    pat = pattern.replace("\\", "/")
    while pat.startswith("./"):
        pat = pat[2:]
    return pat.lstrip("/")


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    pat = _normalize_glob_pattern(pattern)
    parts: list[str] = ["^"]
    i = 0
    n = len(pat)
    while i < n:
        if pat[i : i + 3] == "**/":
            parts.append("(?:.+/)?")
            i += 3
        elif pat[i : i + 2] == "**":
            parts.append(".*")
            i += 2
        elif pat[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif pat[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(pat[i]))
            i += 1
    parts.append("$")
    return re.compile("".join(parts))


def _matches_any(rel_posix: str, filename: str, patterns: tuple[str, ...]) -> bool:
    for pattern in patterns:
        normalized = _normalize_glob_pattern(pattern)
        regex_pat = _glob_to_regex(normalized)
        target = rel_posix if "/" in normalized else filename
        if regex_pat.match(target):
            return True
    return False


def _default_exclude_dirs() -> set[str]:
    exclude_dirs = set(DEFAULT_EXCLUDE_DIRS)
    for extractor in registered_extractors().values():
        exclude_dirs.update(getattr(extractor, "default_exclude_dirs", ()))
    return exclude_dirs


def _normalize_input_paths(paths) -> list[str | os.PathLike]:
    if isinstance(paths, (str, os.PathLike)):
        raw_items: list[str | os.PathLike] = [paths]
    elif isinstance(paths, Iterable):
        raw_items = list(paths)
    else:
        raise TypeError("paths must be a path or sequence of paths.")
    if not raw_items:
        raise ValueError("Provide at least one source file or directory.")
    return raw_items


def _collect_targets(
    raw_items: list[str | os.PathLike],
    *,
    only: tuple[str, ...],
    exclude: tuple[str, ...],
    forced_extractor: SourceExtractor | None = None,
) -> list[tuple[Path, str, SourceExtractor]]:
    default_dirs = _default_exclude_dirs()
    targets: list[tuple[Path, str, SourceExtractor]] = []
    seen_resolved: set[Path] = set()

    for raw in raw_items:
        path = Path(raw)
        if not path.exists():
            raise FileNotFoundError(f"Source path not found: {raw}")

        if path.is_file():
            extractor = forced_extractor or require_extractor(path)
            resolved = path.resolve()
            if resolved in seen_resolved:
                continue
            display = path.as_posix()
            if only and not _matches_any(display, path.name, only):
                continue
            if exclude and _matches_any(display, path.name, exclude):
                continue
            seen_resolved.add(resolved)
            targets.append((path, display, extractor))
            continue

        if path.is_dir():
            for root_str, dirnames, filenames in os.walk(path):
                dirnames[:] = sorted(d for d in dirnames if d not in default_dirs)
                root = Path(root_str)
                for filename in sorted(filenames):
                    candidate = root / filename
                    extractor = get_extractor(candidate)
                    if extractor is None:
                        continue
                    if forced_extractor is not None and extractor.language != forced_extractor.language:
                        continue
                    rel_posix = candidate.relative_to(path).as_posix()
                    name = PurePosixPath(rel_posix).name
                    extractor_globs = tuple(getattr(extractor, "default_exclude_globs", ()))
                    if extractor_globs and _matches_any(rel_posix, name, extractor_globs):
                        continue
                    if only and not _matches_any(rel_posix, name, only):
                        continue
                    if exclude and _matches_any(rel_posix, name, exclude):
                        continue
                    resolved = candidate.resolve()
                    if resolved in seen_resolved:
                        continue
                    seen_resolved.add(resolved)
                    targets.append((candidate, rel_posix, extractor))
            continue

        raise ValueError(f"Unsupported source path type: {raw}")

    return targets


def scan_source_file(path, *, mode: str = "ui", base_dir=None, lang: str | None = None) -> dict:
    """Scan a single source code file and return a standard ui-textmap snapshot."""
    validate_mode(mode)
    forced_extractor = require_extractor_by_language(lang) if lang is not None else None

    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Source file not found: {path}")
    if not file_path.is_file():
        raise IsADirectoryError(f"Expected a source file, got directory: {path}")

    extractor = forced_extractor or require_extractor(file_path)
    if base_dir is not None:
        display = file_path.resolve().relative_to(Path(base_dir).resolve()).as_posix()
    else:
        display = file_path.as_posix()

    content = file_path.read_text(encoding="utf-8")
    entries = extractor.extract(content, file=display, mode=mode)
    return snapshot(
        "source",
        {
            "paths": [display],
            "mode": mode,
            "languages": [extractor.language],
            "files_scanned": 1,
        },
        "source-code-offsets",
        entries,
    )


def scan_source(paths, *, mode: str = "ui", only=None, exclude=None, lang: str | None = None) -> dict:
    """Scan one or more source files or directories and return a text map snapshot."""
    validate_mode(mode)
    forced_extractor = require_extractor_by_language(lang) if lang is not None else None

    raw_items = _normalize_input_paths(paths)
    only_globs = _normalize_globs(only)
    exclude_globs = _normalize_globs(exclude)
    targets = _collect_targets(
        raw_items,
        only=only_globs,
        exclude=exclude_globs,
        forced_extractor=forced_extractor,
    )

    entries: list[dict] = []
    languages: list[str] = []
    seen_langs: set[str] = set()

    for file_path, display_path, extractor in targets:
        content = file_path.read_text(encoding="utf-8")
        entries.extend(extractor.extract(content, file=display_path, mode=mode))
        if extractor.language not in seen_langs:
            seen_langs.add(extractor.language)
            languages.append(extractor.language)

    screen_paths = [Path(p).as_posix() for p in raw_items]
    return snapshot(
        "source",
        {
            "paths": screen_paths,
            "mode": mode,
            "languages": sorted(languages),
            "files_scanned": len(targets),
        },
        "source-code-offsets",
        entries,
    )
