"""Read a note's frontmatter, and write ids into it without touching anything else."""
from __future__ import annotations

from pathlib import Path

import yaml

ID_KEYS = ("text_id", "edition_id", "toc_id", "aligned_to_edition_id")


def read(path) -> dict:
    raw = Path(path).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    if not raw.startswith("---\n"):
        raise ValueError("no YAML frontmatter")
    end = raw.find("\n---", 3)
    if end < 0:
        raise ValueError("frontmatter not closed by ---")
    fm = yaml.safe_load(raw[4:end]) or {}
    if not isinstance(fm, dict):
        raise ValueError("frontmatter is not a mapping")
    return fm


def ids(path) -> dict:
    fm = read(path)
    return {k: str(fm[k]).strip() for k in ID_KEYS if fm.get(k) not in (None, "")}


def write_ids(path, gone=(), **values) -> list:
    """Write these ids. A key that has another id keeps it, unless the library doesn't have that one anymore (`gone`).
    Returns the keys that keep another id."""
    raw = Path(path).read_bytes().decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.replace("\r\n", "\n").split("\n")
    end = lines.index("---", 1)
    current, kept = ids(path), []
    for key, value in values.items():
        if current.get(key) not in (None, value, *gone):
            kept.append(key)
        elif current.get(key) != value:
            line = next((n for n in range(1, end) if lines[n].startswith(f"{key}:")), None)
            if line is None:
                lines.insert(end, f"{key}: {value}")
                end += 1
            else:
                lines[line] = f"{key}: {value}"
    written = newline.join(lines).encode("utf-8")
    if written != raw.encode("utf-8"):
        Path(path).write_bytes(written)
    return kept
