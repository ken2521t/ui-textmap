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


def _normalize_extension(ext: str) -> str:
    cleaned = ext.strip().lower()
    if not cleaned:
        raise ValueError("File extension must not be empty.")
    return cleaned if cleaned.startswith(".") else f".{cleaned}"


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


def supported_extensions() -> tuple[str, ...]:
    """Return sorted file extensions supported by registered extractors."""
    return tuple(sorted(_EXTRACTORS))


def registered_extractors() -> dict[str, SourceExtractor]:
    """Return a copy of the extension-to-extractor registry."""
    return dict(_EXTRACTORS)


from .dart import DartExtractor  # noqa: E402

register_extractor(DartExtractor.extensions, DartExtractor())

__all__ = [
    "DartExtractor",
    "SourceExtractor",
    "get_extractor",
    "register_extractor",
    "registered_extractors",
    "require_extractor",
    "supported_extensions",
]
