"""Build a transliteration: an edition of the root text, in a script that other readers know.

Its blocks have the ids of the root's blocks. It has no title, license, category, authors or table of contents of its
own, because those are the root text's. A note says who it is for in one of two ways:

  file_type: transliteration   `phonetics_for:` has the code of a language, such as `en` or `zh-Hant`
  file_type: edition           `lang_tag:` is one of READERS. The transclusions of the root, the blocks that hold only
                               an editorial note, and the asterisks of *emphasis* are left out.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import yaml

from . import frontmatter, payloads

READERS = {"bo-phonetics": "en", "bo-phonetics-zh": "zh"}
LANGUAGE_CODE = re.compile(r"[a-z]{2,3}(-\w+)*")
TRANSCLUSION = re.compile(r"^[ \t]*!\[\[[^\]]*\]\][ \t]*$", re.M)
EDITORIAL_BLOCK = re.compile(r"^[ \t]*<small>\[Ed:[^\]]*\]</small>[ \t]*\^[\w-]+[ \t]*$", re.M)
MARKUP = re.compile(r"\[Ed:|</?small|!\[\[|\*")


def build(path: Path, root: Path, keep_edits=False) -> dict:
    """The payload of the note. Its metadata is complete, with the language of the readers."""
    note = frontmatter.read(path)
    if note["file_type"] == "transliteration":
        payload = payloads.build(path, "text", keep_edits=keep_edits)
    else:
        payload = _build_phonetics(path, note, frontmatter.read(root))
    reader = payload["edition"]["metadata"].get("phonetics_for", "")
    if not LANGUAGE_CODE.fullmatch(reader):
        raise payloads.BuildError(f"phonetics_for is {reader!r}: write the code of a language, such as en or zh-Hant")
    return {**payload, "toc": []}


def _build_phonetics(path, note, root):
    """The vault's linter and parser read a root text, so they get a copy of the note that looks like one."""
    lines = path.read_text(encoding="utf-8").split("\n")
    body = "\n".join(lines[frontmatter.closing_line(lines) + 1:])
    for left_out in (EDITORIAL_BLOCK, TRANSCLUSION):
        body = left_out.sub("", body)
    body = payloads.EMPHASIS.sub(r"\1", body)
    reader = READERS[note["lang_tag"]]
    head = {
        "title": path.stem,
        "file_type": "root-text",
        "language": {"en": "English", "zh": "Chinese"}[reader],
        "lang_tag": reader,
        "verse_id_format": note.get("verse_id_format"),
        "category_id": root.get("category_id"),
        "license": root.get("license"),
        "source": root.get("source"),
    }
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / path.name
        copy.write_text(f"---\n{yaml.safe_dump(head, allow_unicode=True)}---\n{body}", encoding="utf-8")
        payload = payloads.build(copy, "text", note=path)
    if MARKUP.search(payload["edition"]["content"]):
        raise payloads.BuildError("an editorial note or markup would be sent as text")
    payload["edition"]["metadata"].update(type="transliteration", phonetics_for=reader)
    return payload
