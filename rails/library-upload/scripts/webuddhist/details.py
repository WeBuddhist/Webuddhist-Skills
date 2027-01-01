"""Compare the details of a text, an edition, an audio or a recording with the library's."""
from __future__ import annotations


def _holds(live, note) -> bool:
    """Whether the library has everything that the note says, such as its authors in any order."""
    if isinstance(note, dict):
        return isinstance(live, dict) and all(_holds(live.get(name), value) for name, value in note.items())
    if isinstance(note, list):
        return len(live) == len(note) and all(any(_holds(there, item) for there in live) for item in note)
    return live == note


def differences(live: dict, note: dict) -> dict:
    """The fields of the note to send. What only the library has stays, such as a title in another language."""
    return {name: value for name, value in note.items() if not _holds(live[name], value)}
