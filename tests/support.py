"""A temporary vault, and a library in memory that answers the requests of the skills like the real one.

Import this module before those of a skill, because they look for the vault when they are imported.
"""

from __future__ import annotations

import atexit
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl

REPOSITORY = Path(__file__).resolve().parents[1]
VAULT = Path(tempfile.mkdtemp(prefix="vault-")).resolve()
atexit.register(shutil.rmtree, VAULT, ignore_errors=True)
SCRIPTS = VAULT / "4-SYSTEM" / "scripts"
for folder, files in {
    "linter-root-text": ["lint_text_input.py"],
    "linter-commentary": ["lint_text_input.py"],
    "parser-root-text": ["parser.py"],
    "parser-commentary": ["parser.py"],
    "linter-audio": ["audio_note.py", "lint_audio.py"],
}.items():
    (SCRIPTS / folder).mkdir(parents=True)
    for file in files:
        shutil.copy(REPOSITORY / "tests" / "vault" / file, SCRIPTS / folder)
(VAULT / "1-SOURCES").mkdir()
(VAULT / "4-SYSTEM" / "library-upload.json").write_text(
    json.dumps(
        {
            "frontmatter_env": "home",
            "environments": {
                "home": {"url": "http://home.invalid"},
                "away": {"url": "http://away.invalid"},
                "guarded": {"url": "http://guarded.invalid", "protected": True},
            },
        }
    )
)
os.environ.update(VAULT_ROOT=str(VAULT), HOME_API_KEY="home-key", AWAY_API_KEY="away-key", GUARDED_API_KEY="key")
sys.dont_write_bytecode = True
sys.path[:0] = [
    str(REPOSITORY / "rails" / "library-upload" / "scripts"),
    str(REPOSITORY / "rails" / "edition-spacing-fix" / "scripts"),
]
from webuddhist.api import ApiError, Client  # noqa: E402

TEXT_FIELDS = {
    "title",
    "alt_titles",
    "language",
    "translation_of",
    "commentary_of",
    "license",
    "category_ids",
    "tag_ids",
    "contributions",
    "bdrc",
    "wiki",
    "date",
}
EDITION_FIELDS = {"type", "phonetics_for", "source", "colophon", "bdrc", "wiki"}


def run(main, *arguments) -> tuple[str, int | str | None]:
    """The output and the exit code of a command."""
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = main([str(argument) for argument in arguments])
    except SystemExit as exit:
        code = exit.code
    return output.getvalue(), code


def run_tool(command, **_):
    """Instead of `subprocess.run`: the linters and parsers above without starting Python for each note."""
    _, script, *arguments = command
    spec = importlib.util.spec_from_file_location(Path(script).stem, script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return SimpleNamespace(returncode=module.main(*arguments), stdout="", stderr="")


class FakeLibrary(Client):
    """A library in memory. It has the routes that the skills use, and refuses what the API refuses."""

    instances: dict = {}
    ids = count(1)

    def __init__(self, env):
        super().__init__(env)
        self.texts, self.editions, self.audios, self.recordings = {}, {}, {}, {}
        self.annotations = {kind: {} for kind in ("table-of-contents", "yigchungs", "durchens", "footnotes")}
        self.alignments: dict[tuple, set] = {}  # (source edition, target edition) -> pairs of segment ids
        self.changes: list[str] = []  # the requests that changed something
        self.fail_at = None  # a part of a request that fails

    @classmethod
    def of(cls, env):
        """The same library each time that a command opens it."""
        return cls.instances.setdefault(env.name, cls(env))

    def new_id(self, kind):
        return f"{kind}{next(self.ids)}"

    def call(self, method, path, body=None, content_type="application/json", timeout=None):
        path, _, query = path.partition("?")
        if self.fail_at and self.fail_at in f"{method} {path}":
            self.fail_at = None
            raise ApiError(f"HTTP 503 from {method} {path}", 503)
        for route, name in self.ROUTES:
            if match := re.fullmatch(route, f"{method} {path}"):
                body = json.loads(json.dumps(body))
                arguments = [body] if method in ("POST", "PUT", "PATCH") else []
                result = getattr(self, name)(*match.groups(), *arguments, **dict(parse_qsl(query)))
                if method != "GET":
                    self.changes.append(f"{method} {path}")
                return json.loads(json.dumps(result))
        raise AssertionError(f"the library has no {method} {path}")

    ROUTES = [
        (r"GET /v2/texts", "find_texts"),
        (r"POST /v2/texts", "create_text"),
        (r"GET /v2/texts/(\w+)", "get_text"),
        (r"PATCH /v2/texts/(\w+)", "update_text"),
        (r"PUT /v2/texts/(\w+)/(categories|tags)/(\w+)", "link_text"),
        (r"DELETE /v2/texts/(\w+)/tags/(\w+)", "untag_text"),
        (r"GET /v2/texts/(\w+)/editions", "get_editions"),
        (r"POST /v2/texts/(\w+)/editions", "create_edition"),
        (r"GET /v2/editions/(\w+)", "get_edition"),
        (r"PATCH /v2/editions/(\w+)", "update_edition"),
        (r"PATCH /v2/editions/(\w+)/content", "delete_content"),
        (r"GET /v2/editions/(\w+)/segments", "get_segments"),
        (r"GET /v2/editions/(\w+)/segmentations", "get_segmentations"),
        (r"GET /v2/editions/(\w+)/(table-of-contents|yigchungs|durchens|footnotes)", "get_annotations"),
        (r"POST /v2/editions/(\w+)/(table-of-contents|yigchungs|durchens|footnotes)", "create_annotations"),
        (r"GET /v2/(table-of-contents)/(\w+)", "get_annotation"),
        (r"DELETE /v2/(table-of-contents|yigchungs|durchens|footnotes)/(\w+)", "delete_annotation"),
        (r"PATCH /v2/segmentations/s_(\w+)/segments", "update_segments"),
        (r"POST /v2/segmentations/s_(\w+)/segments", "create_segment"),
        (r"PATCH /v2/segments/(\w+)", "update_segment"),
        (r"GET /v2/segmentations/s_(\w+)/alignments", "get_alignments"),
        (r"GET /v2/segmentations/s_(\w+)/alignments/s_(\w+)", "get_pairs"),
        (r"PUT /v2/segmentations/s_(\w+)/alignments/s_(\w+)", "set_pairs"),
        (r"DELETE /v2/segmentations/s_(\w+)/alignments/s_(\w+)", "delete_pairs"),
        (r"PUT /v2/segments/(\w+)/alignments/(\w+)", "add_pair"),
        (r"POST /v2/texts/(\w+)/audios", "create_audio"),
        (r"(GET|PATCH|DELETE) /v2/audios/(\w+)", "change_audio"),
        (r"POST /v2/audios/(\w+)/recordings", "create_recording"),
        (r"(GET|PATCH|DELETE) /v2/recordings/(\w+)", "change_recording"),
        (r"(GET|PUT|DELETE) /v2/recordings/(\w+)/cues", "change_cues"),
    ]

    @staticmethod
    def _of(collection, id):
        if id not in collection:
            raise ApiError("HTTP 404", 404)
        return collection[id]

    @staticmethod
    def _check_fields(body, known):
        if unknown := body.keys() - known:
            raise ApiError(f"HTTP 422: unknown fields {unknown}", 422)

    # ---- texts

    def find_texts(self, title, language, limit="20"):
        items = [t for t in self.texts.values() if title in t["title"].get(language, "")]
        return {"items": items[: int(limit)], "has_more": len(items) > int(limit)}

    def create_text(self, body):
        self._check_fields(body, TEXT_FIELDS)
        for person in body.get("contributions", []):
            self._check_fields(person, {"type", "role", "bdrc", "id", "wiki"})
        empty = dict.fromkeys(TEXT_FIELDS) | {"category_ids": [], "tag_ids": [], "contributions": [], "alt_titles": []}
        id = self.new_id("t")
        self.texts[id] = {**empty, **body, "id": id, "editions": []}
        return self.texts[id]

    def get_text(self, id):
        return self._of(self.texts, id)

    def update_text(self, id, body):
        self._check_fields(body, TEXT_FIELDS - {"translation_of", "commentary_of"})
        self._of(self.texts, id).update(body)

    def link_text(self, id, kind, other, body):
        linked = self._of(self.texts, id)["category_ids" if kind == "categories" else "tag_ids"]
        linked.append(other)

    def untag_text(self, id, tag):
        self._of(self.texts, id)["tag_ids"].remove(tag)

    # ---- editions and segments

    def get_editions(self, id, type=None):
        self._of(self.texts, id)
        editions = [e for e in self.editions.values() if e["text_id"] == id and type in (None, e["type"])]
        return [{name: value for name, value in edition.items() if name != "segments"} for edition in editions]

    def create_edition(self, text_id, body):
        text, metadata = self._of(self.texts, text_id), body["metadata"]
        self._check_fields(body, {"content", "metadata", "segmentation", "transliteration_of"})
        self._check_fields(metadata, EDITION_FIELDS)
        id = self.new_id("e")
        segments = [
            {
                "id": self.new_id("x"),
                "reference": s["reference"],
                "type": s["type"],
                "text_lines": [body["content"][line["start"] : line["end"]] for line in s["lines"]],
            }
            for s in body["segmentation"]["segments"]
        ]
        self.editions[id] = {
            **dict.fromkeys(EDITION_FIELDS),
            **metadata,
            "id": id,
            "text_id": text_id,
            "segments": segments,
        }
        if metadata["type"] != "transliteration":
            text["editions"].append(id)
        return self.get_edition(id)

    def get_edition(self, id):
        return {name: value for name, value in self._of(self.editions, id).items() if name != "segments"}

    def update_edition(self, id, body):
        self._check_fields(body, EDITION_FIELDS - {"type"})
        self._of(self.editions, id).update(body)

    def _placed(self, edition_id):
        """The segments of an edition with their positions."""
        position, placed = 0, []
        for segment in self._of(self.editions, edition_id)["segments"]:
            lines = []
            for line in segment["text_lines"]:
                lines.append({"start": position, "end": position + len(line)})
                position += len(line)
            placed.append({**segment, "lines": lines})
        return placed

    def get_segments(self, id, offset="0"):
        """Pages of three, so that every test reads several."""
        start, segments = int(offset), self._placed(id)
        return {"items": segments[start : start + 3], "has_more": len(segments) > start + 3}

    def get_segmentations(self, id):
        self._of(self.editions, id)
        return [{"id": f"s_{id}", "is_default": True}]

    def delete_content(self, id, body):
        """The skills only delete whole segments."""
        segments = self._of(self.editions, id)["segments"]
        spans = [(s["lines"][0]["start"], s["lines"][-1]["end"]) for s in self._placed(id)]
        assert body["type"] == "delete"
        gone = segments.pop(spans.index((body["start"], body["end"])))
        for pairs in self.alignments.values():
            pairs.difference_update({pair for pair in pairs if gone["id"] in pair})

    def _edition_of(self, segment_id):
        for id, edition in self.editions.items():
            for segment in edition["segments"]:
                if segment["id"] == segment_id:
                    return id, segment
        raise ApiError("HTTP 404", 404)

    def _check_references(self, edition_id):
        listed = [segment["reference"] for segment in self.editions[edition_id]["segments"]]
        if len(listed) != len(set(listed)):
            raise ApiError("HTTP 409: another segment has this reference", 409)

    def update_segments(self, edition_id, body):
        for change in body:
            self._edition_of(change["id"])[1].update(change)
        self._check_references(edition_id)

    def update_segment(self, id, body):
        self._check_fields(body, {"type", "reference", "text_lines"})
        if not all(body.get("text_lines", ["text"])):
            raise ApiError("HTTP 422: a line without text", 422)
        edition_id, segment = self._edition_of(id)
        segment.update(body)
        self._check_references(edition_id)
        return segment

    def create_segment(self, edition_id, body):
        segments = self.editions[edition_id]["segments"]
        new = {"id": self.new_id("x"), "reference": body["reference"], "type": body["type"]}
        if "lines" in body:
            content = "".join(line for segment in segments for line in segment["text_lines"])
            new["text_lines"] = [content[line["start"] : line["end"]] for line in body["lines"]]
            start, end = body["lines"][0]["start"], body["lines"][-1]["end"]
            index = next(n for n, s in enumerate(self._placed(edition_id)) if s["lines"][-1]["end"] == end)
            old = segments[index]
            lines, old["text_lines"] = old["text_lines"], []
            kept = "".join(lines)[: start - end]
            for line in lines:
                if kept:
                    old["text_lines"].append(line[: len(kept)])
                    kept = kept[len(line) :]
            assert old["text_lines"], "the part has to leave something of the old segment"
            segments.insert(index + 1, new)
        else:
            new["text_lines"] = body["text_lines"]
            ids = [segment["id"] for segment in segments]
            if "after_segment_id" in body:
                segments.insert(ids.index(body["after_segment_id"]) + 1, new)
            else:
                segments.insert(ids.index(body["before_segment_id"]), new)
        self._check_references(edition_id)
        return new

    # ---- annotations

    def get_annotations(self, edition_id, kind):
        return [a for a in self.annotations[kind].values() if a["edition_id"] == edition_id]

    def create_annotations(self, edition_id, kind, body):
        created = []
        for annotation in body if isinstance(body, list) else [body]:
            id = self.new_id("a")
            self.annotations[kind][id] = {**annotation, "id": id, "edition_id": edition_id}
            created.append(self.annotations[kind][id])
        return created if isinstance(body, list) else created[0]

    def get_annotation(self, kind, id):
        return self._of(self.annotations[kind], id)

    def delete_annotation(self, kind, id):
        self._of(self.annotations[kind], id)
        del self.annotations[kind][id]

    # ---- alignments, which are named by the editions

    def get_alignments(self, id):
        return [
            {
                "source_segmentation_id": f"s_{source}",
                "target_segmentation_id": f"s_{target}",
                "source_edition_id": source,
                "target_edition_id": target,
            }
            for (source, target), pairs in self.alignments.items()
            if pairs and id in (source, target)
        ]

    def get_pairs(self, source, target, offset="0"):
        pairs, start = sorted(self.alignments[source, target]), int(offset)
        return {
            "items": [
                {"source_segment": self._edition_of(own)[1], "target_segment": self._edition_of(root)[1]}
                for own, root in pairs[start : start + 3]
            ],
            "has_more": len(pairs) > start + 3,
        }

    def set_pairs(self, source, target, body):
        ids = [{s["reference"]: s["id"] for s in self.editions[id]["segments"]} for id in (source, target)]
        try:
            self.alignments[source, target] = {
                (ids[0][pair["source_segment_reference"]], ids[1][pair["target_segment_reference"]])
                for pair in body["alignments"]
            }
        except KeyError as error:
            raise ApiError(f"HTTP 422: no segment {error}", 422) from None

    def delete_pairs(self, source, target):
        del self.alignments[source, target]

    def add_pair(self, source, target, body):
        key = self._edition_of(source)[0], self._edition_of(target)[0]
        self.alignments.setdefault(key, set()).add((source, target))

    # ---- audio

    def create_audio(self, text_id, body):
        self._of(self.texts, text_id)
        id = self.new_id("u")
        self.audios[id] = {"title": None, "contributions": [], **body, "id": id, "recordings": []}
        return self.audios[id]

    def change_audio(self, method, id, body=None):
        audio = self._of(self.audios, id)
        if method == "PATCH":
            audio.update(body)
        elif method == "DELETE":
            if audio["recordings"]:
                raise ApiError("HTTP 409: it has recordings", 409)
            del self.audios[id]
        return audio

    def upload(self, path, metadata, file, content_type):
        return self.call("POST", path, {"metadata": metadata, "file": file.name, "content_type": content_type})

    def create_recording(self, audio_id, body):
        id = self.new_id("r")
        self.audios[audio_id]["recordings"].append(id)
        self.recordings[id] = {**body["metadata"], "id": id, "audio_id": audio_id, "file": body["file"], "cues": []}
        return self.recordings[id]

    def change_recording(self, method, id, body=None):
        recording = self._of(self.recordings, id)
        if method == "PATCH":
            self._check_fields(body, recording.keys() - {"id", "edition_id"})
            recording.update(body)
        elif method == "DELETE":
            self.audios[recording["audio_id"]]["recordings"].remove(id)
            del self.recordings[id]
        return recording

    def change_cues(self, method, id, body=None):
        recording = self._of(self.recordings, id)
        if method != "GET":
            recording["cues"] = body or []
        return recording["cues"]
