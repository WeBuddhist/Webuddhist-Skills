"""The recitations of a vault on one environment of the library.

A note has an audio, which belongs to a text, with one recording that follows an edition of the text. Its cues tell when
each part of the edition is heard. The vault's own linter reads the notes. The ledger has the ids, and a hash of the
file that was sent.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from functools import cache, partial
from pathlib import Path

from . import payloads
from .details import differences
from .ledger import Ledger
from .plan import Impossible, Step
from .vault import LEDGERS, TOOLS, rel

LINTER = TOOLS / "linter-audio"
if not (LINTER / "lint_audio.py").is_file():
    raise SystemExit(f"no audio linter at {LINTER}: copy 4-SYSTEM/scripts/linter-audio/ from rails-template")
sys.path.insert(0, str(LINTER))
import audio_note  # noqa: E402
import lint_audio  # noqa: E402

FIX = {
    "new": "push",
    "partial": "push --only recording,cues",
    "cues-pending": "push --only cues",
    "cues-changed": "push --only cues",
    "cues-extra": "delete --only cues (ask first)",
    "file-changed": "replace",
    "recording-edition": "replace",
    "audio-details": "update --only audio",
    "recording-details": "update --only recording",
    "blocked": "fix the note",
    "text-not-on-env": "push the root text first",
    "root-outdated": "update the root text first",
    "twin": "nothing: the other note is the one on the library",
    "extra-recordings": "check by hand",
    "gone": "check by hand",
}
MARKUP = re.compile(r"\[\^[^\]]+\]|\[Ed:[^\]]*\]|</?\w+>|\*")  # footnotes, editorial notes, tags and emphasis
STOP = ("blocked", "text-not-on-env", "root-outdated", "twin", "gone")


@dataclass
class Item:
    note: object
    lint: dict
    entry: dict                                       # in the ledger
    flags: dict = field(default_factory=dict)
    audio_fields: dict = field(default_factory=dict)  # the details to change
    recording_fields: dict = field(default_factory=dict)
    cues: list = field(default_factory=list)          # of the note

    @property
    def path(self):
        return self.note.path

    @property
    def recording(self):
        return self.lint["recordings"][0]

    @property
    def title(self):
        return " · ".join(_name(self.path))

    @property
    def link(self):
        return f"[[{Path(rel(self.path)).with_suffix('').as_posix()}|{self.title}]]"


class Library:
    def __init__(self, env, client, audio_dir=None):
        self.env, self.client = env, client
        self.ledger = Ledger(env.name, "audio")
        if audio_dir:
            audio_note.set_files_root(audio_dir)

    def record(self, item, **values):
        item.entry = self.ledger.entry(item.note.stem)
        item.entry.update(values, note=rel(item.path))
        self.ledger.save()


def _name(path) -> tuple[str, str]:
    """The folder of the text and the name of the file, which are the same in every copy of a note."""
    path = Path(path)
    folder = path.parent.parent if path.parent.name == "audio" else path.parent
    return folder.name, path.name


# ------------------------------------------------------------------ compare

def assess_all(paths, library, artist_op=None) -> list[Item]:
    items, files, segments = [], {}, cache(library.client.segments)
    for path in lint_audio.collect(paths):
        note = audio_note.parse_note(path)
        if not artist_op or any(person.op == artist_op for person in note.contributors):
            lint = lint_audio.lint(note, do_hash=True, seen_files=files)
            lint["audio_input"]["contributions"] = payloads.contributions(lint["audio_input"]["contributions"])
            item = Item(note, lint, library.ledger.get(note.stem, {}))
            _assess(item, library.client, segments)
            items.append(item)
    _find_twins(items)
    return items


def _assess(item, client, segments):
    flags, entry, lint = item.flags, item.entry, item.lint
    if entry.get("note") and _name(entry["note"]) != _name(item.path):
        flags["twin"] = f"{entry['note']} has the same text and artist"
        return
    problems = [f"[{error['code']}] {error['message']}" for error in lint["errors"]]
    if len(lint["recordings"]) != 1:
        problems.append(f"it has {len(lint['recordings'])} recordings, and not one")
    if problems:
        flags["blocked"] = "; ".join(problems)
        return
    if not entry.get("audio_id") and not client.find(f"/v2/texts/{lint['text_id']}"):
        flags["text-not-on-env"] = f"text {lint['text_id']}"
        return
    missing = _place_cues(item, segments) if lint["cue_sources"] else []
    if missing:
        flags["root-outdated"] = f"edition {lint['edition_id']} doesn't have this text at {', '.join(missing)}"
        return
    if not entry.get("audio_id"):
        flags["new"] = ""
        return

    audio = client.find(f"/v2/audios/{entry['audio_id']}")
    if not audio:
        flags["gone"] = f"audio {entry['audio_id']}"
        return
    item.audio_fields = differences(audio, lint["audio_input"])
    if item.audio_fields:
        flags["audio-details"] = ", ".join(item.audio_fields)
    recording_id = entry.get("recording_id")
    others = [id for id in audio["recordings"] if id != recording_id]
    if others:
        flags["extra-recordings"] = f"the audio also has {', '.join(others)}"
    if not recording_id:
        flags["partial"] = "the audio has no recording of this note"
    elif recording_id not in audio["recordings"]:
        flags["gone"] = f"recording {recording_id}"
    else:
        _assess_recording(item, client)
    if not flags:
        flags["ok"] = ""


def _place_cues(item, segments) -> list[str]:
    """Find each timed block of the root text in the edition. The ones that the edition doesn't have are returned."""
    missing, live = [], {segment["reference"]: segment for segment in segments(item.lint["edition_id"])}
    for cue in item.lint["cue_sources"]:
        block, segment = item.note.root_blocks.get(cue["ref"]), live.get(cue["ref"])
        if block and segment and _letters(block["text"]) == _letters("".join(segment["text_lines"])):
            span = {"start": segment["lines"][0]["start"], "end": segment["lines"][-1]["end"]}
            item.cues.append({"span": span, "start_ms": cue["start_ms"], "end_ms": cue["end_ms"]})
        else:
            missing.append(f"^{cue['ref']}")
    return missing


def _letters(text) -> str:
    return lint_audio.norm(MARKUP.sub("", text))


def _assess_recording(item, client):
    flags, path = item.flags, f"/v2/recordings/{item.entry['recording_id']}"
    live, metadata = client.get(path), item.recording["metadata"]
    if item.recording.get("sha256") and item.recording["sha256"] != item.entry.get("sha256"):
        flags["file-changed"] = f"{Path(item.recording['file']).name} isn't the file that was sent"
    if live["edition_id"] != metadata["edition_id"]:
        flags["recording-edition"] = f"it follows {live['edition_id']}, and not {metadata['edition_id']}"
    item.recording_fields = differences(live, {name: value for name, value in metadata.items() if name != "edition_id"})
    if item.recording_fields:
        flags["recording-details"] = ", ".join(item.recording_fields)
    there, wanted = (
        sorted((cue["start_ms"], cue["end_ms"], cue["span"]["start"], cue["span"]["end"]) for cue in cues)
        for cues in (client.get(f"{path}/cues"), item.cues)
    )
    if there != wanted:
        state = "cues-pending" if not there else "cues-changed" if wanted else "cues-extra"
        flags[state] = f"{len(wanted)} in the note, {len(there)} on the library"


def _find_twins(items):
    """Two notes can have the same text and artist. Only one is sent, or the text would get the same recitation twice:
    the one that is on another environment, else the first without a problem."""
    sent = {}
    for path in sorted(LEDGERS.glob("*/audio.json")):
        for key, entry in json.loads(path.read_text(encoding="utf-8")).items():
            if entry.get("audio_id") and entry.get("note"):
                sent.setdefault(key, _name(entry["note"]))
    chosen = {}
    for item in sorted(items, key=lambda item: (_name(item.path) != sent.get(item.note.stem), "blocked" in item.flags)):
        if "twin" in item.flags or item.entry.get("audio_id"):
            continue
        first = chosen.setdefault(item.note.stem, item)
        if first is not item:
            item.flags = {"twin": f"{rel(first.path)} has the same text and artist"}


# ------------------------------------------------------------------ change

def push(item, library, only) -> list[Step]:
    """Create what is missing."""
    flags, steps = item.flags, []
    creates_recording = "new" in flags or "partial" in flags
    if "new" in flags:
        if not {"audio", "recording"} <= only:
            raise Impossible(f"it isn't on {library.env.name} yet, so --only needs audio,recording")
        steps.append(Step(f"POST /v2/texts/{item.lint['text_id']}/audios", partial(_post_audio, item, library)))
    if creates_recording and "recording" in only:
        if "extra-recordings" in flags:
            raise Impossible(f"{flags['extra-recordings']}: check by hand whether it is this one")
        steps.append(_recording_step(item, library))
    if "cues" in only and item.cues and (creates_recording or {"cues-pending", "cues-changed"} & flags.keys()):
        if {"file-changed", "recording-edition"} & flags.keys():
            raise Impossible("the recording has to be replaced, which also sends the cues")
        steps.append(_cues_step(item, library))
    return steps


def update(item, library, only) -> list[Step]:
    """Change the details that differ."""
    steps = []
    for part, fields in (("audio", item.audio_fields), ("recording", item.recording_fields)):
        if part in only and fields:
            path = f"/v2/{part}s/{item.entry[f'{part}_id']}"
            steps.append(Step(f"PATCH {path}  ({', '.join(fields)})", partial(_call, library, "PATCH", path, fields)))
    return steps


def replace(item, library, _) -> list[Step]:
    """Send a recording again whose file or edition is another one now."""
    if not {"file-changed", "recording-edition"} & item.flags.keys():
        return []
    path = f"/v2/recordings/{item.entry['recording_id']}"
    steps = [_recording_step(item, library), Step(f"DELETE {path}", partial(_call, library, "DELETE", path))]
    return [*steps, _cues_step(item, library)] if item.cues else steps


def delete(item, library, only) -> list[Step]:
    if not item.entry.get("audio_id"):
        raise Impossible(f"it isn't on {library.env.name}")
    steps = []
    for part in ("cues", "recording", "audio"):
        id = item.entry.get("audio_id" if part == "audio" else "recording_id")
        if part in only and id:
            path = {"cues": f"recordings/{id}/cues", "recording": f"recordings/{id}", "audio": f"audios/{id}"}[part]
            steps.append(Step(f"DELETE /v2/{path}", partial(_delete, item, library, part, f"/v2/{path}")))
    return steps


def _call(library, method, path, body=None):
    library.client.call(method, path, body)


def _post_audio(item, library):
    audio = library.client.call("POST", f"/v2/texts/{item.lint['text_id']}/audios", item.lint["audio_input"])
    library.record(item, audio_id=audio["id"])


def _recording_step(item, library):
    if not item.recording.get("file"):
        raise Impossible("its file isn't here: download it, or name its folder with --audio-dir")
    size = item.recording["size_bytes"] / 2**20
    return Step(f"send {Path(item.recording['file']).name}  ({size:.1f} MB)", partial(_post_recording, item, library))


def _post_recording(item, library):
    recording = item.recording
    sent = library.client.upload(f"/v2/audios/{item.entry['audio_id']}/recordings", recording["metadata"],
                                 Path(recording["file"]), recording["content_type"])
    library.record(item, recording_id=sent["id"], file=recording["file"], sha256=recording["sha256"])


def _cues_step(item, library):
    return Step(f"PUT the cues of the recording  ({len(item.cues)})", partial(_put_cues, item, library))


def _put_cues(item, library):
    library.client.call("PUT", f"/v2/recordings/{item.entry['recording_id']}/cues", item.cues)


def _delete(item, library, part, path):
    library.client.call("DELETE", path)
    if part != "cues":
        del item.entry[f"{part}_id"]
        library.ledger.save()
