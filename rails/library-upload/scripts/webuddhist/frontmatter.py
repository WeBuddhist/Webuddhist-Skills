"""Read a note's frontmatter, and write ids into it without touching anything else."""
from __future__ import annotations

from pathlib import Path

import yaml

ID_KEYS = ("text_id", "edition_id", "toc_id", "aligned_to_edition_id")


def closing_line(lines) -> int:
    """The index of the line that closes the frontmatter, or 0 when a note has none."""
    if not lines[0].lstrip("\ufeff").startswith("---"):
        return 0
    return next((n for n, line in enumerate(lines) if n and line.startswith("---")), 0)


def read(path) -> dict:
    lines = Path(path).read_bytes().decode().split("\n")
    end = closing_line(lines)
    if not end:
        raise ValueError("no YAML frontmatter between two lines with ---")
    fields = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(fields, dict):
        raise ValueError("frontmatter is not a mapping")
    return fields


def ids(path) -> dict:
    fields = read(path)
    return {key: str(fields[key]).strip() for key in ID_KEYS if fields.get(key) not in (None, "")}


def write_ids(path, gone=(), **values) -> list:
    """Write these ids. A key that has another id keeps it, unless the library doesn't have that one anymore (`gone`).
    Returns the keys that keep another id."""
    raw = Path(path).read_bytes().decode()
    lines = raw.split("\n")
    end = closing_line(lines)
    line_end = "\r" if lines[0].endswith("\r") else ""
    current, kept = ids(path), []
    for key, value in values.items():
        if current.get(key) not in (None, value, *gone):
            kept.append(key)
        elif current.get(key) != value:
            line = next((n for n in range(1, end) if lines[n].startswith(f"{key}:")), None)
            if line is None:
                line = end
                lines.insert(end, "")
                end += 1
            lines[line] = f"{key}: {value}{line_end}"
    written = "\n".join(lines)
    if written != raw:
        Path(path).write_bytes(written.encode())
    return kept
