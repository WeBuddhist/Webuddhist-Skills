"""A small stand-in for the reader of audio notes in a vault. These notes are JSON."""

import json
from types import SimpleNamespace


def set_files_root(path):
    pass


def parse_note(path):
    note = json.loads(path.read_text(encoding="utf-8"))
    return SimpleNamespace(
        path=path,
        stem=note["key"],
        contributors=[SimpleNamespace(op=note.get("artist"))],
        root_blocks={reference: {"text": text} for reference, text in note["root"].items()},
        note=note,
    )
