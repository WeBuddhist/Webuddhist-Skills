"""A small stand-in for the linter of audio notes in a vault."""

import copy
from pathlib import Path


def collect(paths):
    return sorted(
        note for path in paths for note in ([Path(path)] if Path(path).is_file() else Path(path).rglob("*.md"))
    )


def norm(text):
    return "".join(text.split())


def lint(note, do_hash, seen_files):
    return {"errors": [], "cue_sources": [], **copy.deepcopy(note.note["lint"])}
