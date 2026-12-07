"""Extensible registry of static source-code text extractors."""
from pathlib import Path
from typing import Protocol


class SourceExtractor(Protocol):
    """Protocol implemented by language-specific source text extractors."""

    language: str
    extensions: tuple[str, ...]
    default_exclude_dirs: tuple[str, ...]
    default_exclude_globs: tuple[str, ...]

    def extract(self, content: str, *, file: str, mode: str = "ui") -> list[dict]:
        """Extract text occurrence entries from source file content."""


_EXTRACTORS: dict[str, SourceExtractor] = {}

_LANGUAGE_ALIASES = {
    "js": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "htm": "html",
    "kt": "kotlin",
    "py": "python",
    "android-xml": "xml",
}


def _normalize_extension(ext: str) -> str:
    cleaned = ext.strip().lower()
    if not cleaned:
        raise ValueError("File extension must not be empty.")
    return cleaned if cleaned.startswith(".") else f".{cleaned}"


def normalize_language_name(language: str) -> str:
    """Normalize a language name or short alias (e.g. 'ts' -> 'typescript')."""
    cleaned = language.strip().lower()
    if not cleaned:
        raise ValueError("Language name must not be empty.")
    return _LANGUAGE_ALIASES.get(cleaned, cleaned)


def register_extractor(extensions, extractor: SourceExtractor, *, overwrite: bool = False) -> None:
    """Register a source extractor for one or more file extensions."""
    if isinstance(extensions, str):
        extensions = (extensions,)
    ext_list = [_normalize_extension(ext) for ext in extensions]
    if not ext_list:
        raise ValueError("Provide at least one file extension.")
    for ext in ext_list:
        if ext in _EXTRACTORS and not overwrite:
            raise ValueError(f"An extractor is already registered for extension {ext!r}.")
    for ext in ext_list:
        _EXTRACTORS[ext] = extractor


def get_extractor(path_or_ext) -> SourceExtractor | None:
    """Return the registered extractor for a file path or extension, if any."""
    raw = str(path_or_ext).strip()
    if not raw:
        return None
    suffix = Path(raw).suffix.lower()
    if suffix:
        return _EXTRACTORS.get(suffix)
    if raw.startswith("."):
        return _EXTRACTORS.get(raw.lower())
    return None


def require_extractor(path_or_ext) -> SourceExtractor:
    """Return the registered extractor for a path or raise ValueError if unsupported."""
    extractor = get_extractor(path_or_ext)
    if extractor is None:
        supported = ", ".join(supported_extensions()) or "(none)"
        raise ValueError(
            f"Unsupported source file {str(path_or_ext)!r}. Supported extensions: {supported}."
        )
    return extractor


def get_extractor_by_language(language: str) -> SourceExtractor | None:
    """Return the registered extractor matching a language name or alias."""
    target = normalize_language_name(language)
    for extractor in _EXTRACTORS.values():
        if extractor.language.lower() == target:
            return extractor
    return None


def require_extractor_by_language(language: str) -> SourceExtractor:
    """Return the registered extractor for a language name or raise ValueError."""
    extractor = get_extractor_by_language(language)
    if extractor is None:
        supported = ", ".join(sorted(supported_languages())) or "(none)"
        raise ValueError(
            f"Unsupported source language {language!r}. Supported languages: {supported}."
        )
    return extractor


def supported_extensions() -> tuple[str, ...]:
    """Return sorted file extensions supported by registered extractors."""
    return tuple(sorted(_EXTRACTORS))


def supported_languages() -> dict[str, tuple[str, ...]]:
    """Return a sorted mapping of language names to their registered extensions."""
    grouped: dict[str, list[str]] = {}
    for ext, extractor in sorted(_EXTRACTORS.items()):
        grouped.setdefault(extractor.language, []).append(ext)
    return {lang: tuple(exts) for lang, exts in sorted(grouped.items())}


def registered_extractors() -> dict[str, SourceExtractor]:
    """Return a copy of the extension-to-extractor registry."""
    return dict(_EXTRACTORS)


from .dart import DartExtractor  # noqa: E402
from .javascript import JavaScriptExtractor, TypeScriptExtractor  # noqa: E402
from .kotlin import KotlinExtractor  # noqa: E402
from .markup import HtmlExtractor, SvelteExtractor, VueExtractor  # noqa: E402
from .python_ui import PythonExtractor  # noqa: E402
from .swift import SwiftExtractor  # noqa: E402
from .xml_ui import AndroidXmlExtractor  # noqa: E402

for _cls in (
    DartExtractor,
    JavaScriptExtractor,
    TypeScriptExtractor,
    HtmlExtractor,
    VueExtractor,
    SvelteExtractor,
    AndroidXmlExtractor,
    KotlinExtractor,
    SwiftExtractor,
    PythonExtractor,
):
    register_extractor(_cls.extensions, _cls())

__all__ = [
    "AndroidXmlExtractor",
    "DartExtractor",
    "HtmlExtractor",
    "JavaScriptExtractor",
    "KotlinExtractor",
    "PythonExtractor",
    "SourceExtractor",
    "SvelteExtractor",
    "SwiftExtractor",
    "TypeScriptExtractor",
    "VueExtractor",
    "get_extractor",
    "get_extractor_by_language",
    "normalize_language_name",
    "register_extractor",
    "registered_extractors",
    "require_extractor",
    "require_extractor_by_language",
    "supported_extensions",
    "supported_languages",
]
