import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import regex


def grapheme_clusters(text):
    """Split text into Unicode grapheme cluster entries with code point spans."""
    return [
        {"text": part.group(), "start": part.start(), "end": part.end(), "rects": None}
        for part in regex.finditer(r"\X", text)
    ]


def native_entry(text, role, path, bounds, origin, context, identifier=None):
    return dict(text=text, role=role, path=path, bounds=bounds, origin=origin,
                context=context, identifier=identifier, characters=grapheme_clusters(text))


def source_entry(
    text,
    *,
    file,
    line,
    column,
    start_offset,
    end_offset,
    role,
    origin,
    context,
    identifier=None,
    interpolations=None,
    language=None,
):
    """Build a source-code text occurrence using the standard snapshot entry schema."""
    interp_list = list(interpolations or [])
    entry = dict(
        text=text,
        origin=origin,
        path=f"{file}:{line}:{column}",
        role=role,
        context=list(context),
        identifier=identifier,
        bounds=None,
        file=file,
        line=line,
        column=column,
        start_offset=start_offset,
        end_offset=end_offset,
        has_interpolation=bool(interp_list),
        interpolations=interp_list,
        characters=grapheme_clusters(text),
    )
    if language is not None:
        entry["language"] = language
    return entry


def snapshot(environment, screen, coordinates, entries):
    return dict(schema_version=1, environment=environment, screen=screen,
                coordinate_space=coordinates, entries=entries)


def write_map(result, destination):
    """Write UTF-8 JSON; replace the destination only after serialization succeeds."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent,
                            delete=False) as temporary:
        name = temporary.name
        try:
            json.dump(result, temporary, ensure_ascii=False, indent=2, allow_nan=False)
            temporary.write("\n")
            temporary.close()
            os.replace(name, destination)
        finally:
            temporary.close()
            Path(name).unlink(missing_ok=True)
