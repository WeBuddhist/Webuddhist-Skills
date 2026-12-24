"""Build a note's payloads with the vault's OWN shared linter and parser.

    text / translation  -> 4-SYSTEM/scripts/linter-root-text  + parser-root-text
    commentary          -> 4-SYSTEM/scripts/linter-commentary + parser-commentary

These are the tools every rails vault keeps in step with rails-template; using them
(rather than a copy bundled in the skill) means what is uploaded is exactly what the
vault's linter checked and its parser produced: text, edition (content + segmentation),
table of contents, yigchungs, durchens, footnotes and, for a translation or commentary,
the alignment to its root.

The linters fill in some frontmatter in place (language name, lang_tag, translation_of /
commentary_of, category_id). A read-only command must not change notes, so the note is
put back byte for byte afterwards unless `keep_edits` (a real upload) is set.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from .vault import CONFIG, TOOLS, VAULT, rel

TOOLSETS = {
    "root": ("linter-root-text", "parser-root-text"),
    "commentary": ("linter-commentary", "parser-commentary"),
}


# Optional, in 4-SYSTEM/library-upload.json (off unless set):
#   "reader_text": {"ed_note": "—", "strip_emphasis": true}
# ed_note         what readers get in place of an editorial note [Ed: …]; the segment stays
# strip_emphasis  drop the asterisks of *emphasis* (Markdown, not text)
# The note in the vault is never changed: only the copy the parser reads.
ED_NOTE = re.compile(r"\[Ed:[^\]]*\]")
EMPHASIS = re.compile(r"(?<!\*)\*(?!\*)([^*\n]+)\*(?!\*)")


class BuildError(Exception):
    pass


def reader_text(raw: str) -> str:
    """The note as readers should get it, by the vault's `reader_text` setting. Frontmatter untouched."""
    cfg = CONFIG.get("reader_text") or {}
    end = raw.find("\n---", 3)
    if not cfg or not raw.startswith("---") or end < 0:
        return raw
    head, body = raw[:end + 4], raw[end + 4:]
    if cfg.get("ed_note"):
        body = ED_NOTE.sub(lambda m: cfg["ed_note"], body)
    if cfg.get("strip_emphasis"):
        body = EMPHASIS.sub(r"\1", body)
    return head + body


def _tools(kind):
    lint_dir, parse_dir = TOOLSETS["commentary" if kind == "commentary" else "root"]
    linter, parser = TOOLS / lint_dir / "lint_text_input.py", TOOLS / parse_dir / "parser.py"
    for t in (linter, parser):
        if not t.is_file():
            raise BuildError(f"{t.relative_to(VAULT) if VAULT in t.parents else t} not found: this vault needs "
                             "rails-template's shared linter and parser (4-SYSTEM/scripts/)")
    return linter, parser


def _find(folder: Path, name: str):
    p = folder / name
    if p.exists():
        return p
    want = unicodedata.normalize("NFC", name)
    if folder.is_dir():
        for q in folder.iterdir():
            if unicodedata.normalize("NFC", q.name) == want:
                return q
    return None


def _load(folder, name, key=None, default=None):
    p = _find(folder, name) if folder else None
    if not p:
        return default
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get(key, default) if key else data


def _name_source(lint_out, stem, note):
    """Make the lint output(s) name the note itself, as a vault path, when a copy of it was linted.
    The file times stay: `build` compares them."""
    for name in (f"{stem}.lint.json", f"{stem}.lint.errors.json"):
        p = _find(lint_out, name)
        if not p:
            continue
        raw, times = p.read_bytes().decode("utf-8"), p.stat()
        was = json.loads(raw).get("source")
        if was and was != rel(note):
            line = '"source": ' + json.dumps(was, ensure_ascii=False)
            p.write_bytes(raw.replace(line, '"source": ' + json.dumps(rel(note), ensure_ascii=False), 1).encode("utf-8"))
            os.utime(p, ns=(times.st_atime_ns, times.st_mtime_ns))


def build(path, kind, keep_edits=False, note=None) -> dict:
    """-> {text, edition, toc (sections), yigchungs, durchens, footnotes, alignment (pairs),
    transliteration (script, transliteration_of … for file_type transliteration), lint}.
    `note`: the vault note `path` is a temporary copy of; the lint output names it as its source."""
    path = Path(path).resolve()
    linter, parser = _tools(kind)
    stem = path.stem
    snapshot = path.read_bytes()
    try:
        r = subprocess.run([sys.executable, str(linter), str(path)], cwd=VAULT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        lint_out = linter.parent / "output"
        if note:
            _name_source(lint_out, stem, note)
        ok = _find(lint_out, f"{stem}.lint.json")
        bad = _find(lint_out, f"{stem}.lint.errors.json")
        if r.returncode != 0 or not ok or (bad and bad.stat().st_mtime > ok.stat().st_mtime):
            errors = _load(lint_out, f"{stem}.lint.errors.json", "errors") or [
                (r.stderr or r.stdout).strip()[-400:] or "the linter failed"]
            raise BuildError("lint: " + "; ".join(str(e) for e in errors[:6]))
        out = parser.parent / "output"
        old = _find(out, stem)
        if old and old.is_dir():
            shutil.rmtree(old)                  # no stale alignment/yigchung files from an earlier run
        source = path.read_bytes().decode("utf-8")
        clean = reader_text(source)
        out.mkdir(exist_ok=True)
        # inside the vault: the parser looks for the root note upwards from the file it reads
        with tempfile.TemporaryDirectory(dir=out, prefix="reader-") as tmp:
            read = path
            if clean != source:
                read = Path(tmp) / path.name
                read.write_bytes(clean.encode("utf-8"))
            p = subprocess.run([sys.executable, str(parser), str(read), str(ok)], cwd=VAULT, capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
        folder = _find(out, stem)
        if p.returncode != 0 or not folder:
            raise BuildError("parse: " + ((p.stderr or p.stdout).strip()[-400:] or "the parser failed"))
        edition = _load(folder, f"{stem}.edition.json")
        if not edition:
            raise BuildError("parse: no edition.json")
        return {
            "text": _load(folder, f"{stem}.text.json", default={}),
            "edition": edition,
            "toc": _load(folder, f"{stem}.toc.json", "sections", []),
            "yigchungs": _load(folder, f"{stem}.yigchungs.json", "yigchungs", []),
            "durchens": _load(folder, f"{stem}.durchens.json", "durchens", []),
            "footnotes": _load(folder, f"{stem}.footnotes.json", "footnotes", []),
            "alignment": _load(folder, f"{stem}.alignment.json", "alignments", None),
            "transliteration": _load(folder, f"{stem}.transliteration.json", default=None),
            "lint": json.loads(ok.read_text(encoding="utf-8")),
        }
    finally:
        if not keep_edits and path.read_bytes() != snapshot:
            path.write_bytes(snapshot)
