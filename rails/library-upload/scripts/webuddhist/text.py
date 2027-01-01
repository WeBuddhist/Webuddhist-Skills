"""The root texts, translations, commentaries and transliterations of a vault on one environment of the library.

`assess_all` builds each note with the vault's own linter and parser, compares it with the library, and writes what
differs in its `flags`. FIX has all of them, with what to do about each. `push`, `update` and `delete` list the steps
of a command for a note.

A translation or commentary is a text of its own, aligned with its root segment by segment. A transliteration is an
edition of the root text, whose segments have the references of the root's.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import yaml

from . import frontmatter, payloads, transliteration
from .details import differences
from .ledger import Ledger
from .plan import Impossible, Step
from .segments import Changes, from_payload, references
from .vault import FRONTMATTER_ENV, REPORTS, VAULT, folders, rel

FILE_TYPES = {
    "text": ("root-text", "edition"),
    "translation": ("translation",),
    "commentary": ("commentary",),
    "transliteration": ("transliteration", "edition"),
}
# The field of a text that names its root.
ROOT_FIELDS = {"translation": "translation_of", "commentary": "commentary_of"}
# The paths of the annotations in the API.
ANNOTATIONS = {
    "toc": "table-of-contents",
    "yigchungs": "yigchungs",
    "durchens": "durchens",
    "footnotes": "footnotes",
}
ID_PATHS = {"text_id": "/v2/texts", "edition_id": "/v2/editions", "toc_id": "/v2/table-of-contents"}
# The fields of an annotation that only the library fills in.
ONLY_THERE = ("id", "edition_id", "text_id", "segment_id", "metadata")
LINK = re.compile(r"\[\[([^\]|#]+)")

FIX = {
    "new": "push",
    "edition-missing": "push: it adds the edition to the text that is already there",
    "unrecorded": "push: it only notes the id of the edition that is already there",
    "details-changed": "update --only details",
    "segments-differ": "update --only segments",
    "tags-extra": "delete --only tags, or add them to the note",
    "alignment-missing": "push --only alignment",
    "alignment-differs": "update --only alignment",
    "alignment-reversed": "update --only alignment",
    "alignment-blocked": "see the reason",
    "ids-stale": "update --only ids",
    "ids-differ": "check by hand which one is this note's",
    "root-not-on-env": "push the root text first",
    "root-outdated": "update the root text first",
    "blocked": "fix the note",
    "title-taken": "check by hand whether it is this note's text",
    "twin": "check by hand whether it is this note's transliteration",
    "link-differs": "ask a developer: the root of a text can't be changed",
    "gone": "check by hand",
}
for _kind in ANNOTATIONS:
    FIX[f"{_kind}-missing"] = f"push --only {_kind}"
    FIX[f"{_kind}-differs"] = f"update --only {_kind}"
    FIX[f"{_kind}-extra"] = f"delete --only {_kind} (ask first)"
STOP = ("blocked", "root-not-on-env", "root-outdated", "title-taken", "twin", "link-differs", "gone")


@dataclass
class Root:
    """The note of a root text, and its edition on the library."""

    text_id: str | None
    edition_id: str | None
    in_note: list | None                # the references of its segments, or None when the note has an error
    on_library: list = field(default_factory=list)


@dataclass
class Item:
    """A note, and how the library differs from it."""

    kind: str
    path: Path
    flags: dict = field(default_factory=dict)
    root_path: Path | None = None
    root: Root | None = None
    payload: dict = field(default_factory=dict)
    segments: list = field(default_factory=list)
    pairs: list = field(default_factory=list)         # the references of this text and the root that are aligned
    text_id: str | None = None                        # of the root text for a transliteration
    edition_id: str | None = None
    fields: dict = field(default_factory=dict)        # the details to change
    links: list = field(default_factory=list)         # the paths of missing categories and tags
    extra_tags: list = field(default_factory=list)
    changes: Changes | None = None
    alignment: dict | None = None                     # with the root, on the library
    stale_ids: dict = field(default_factory=dict)     # in the frontmatter: name -> (old id, new id)

    @property
    def title(self):
        return self.path.stem

    @property
    def link(self):
        return f"[[{Path(rel(self.path)).with_suffix('').as_posix()}|{self.title}]]"


class Library:
    """One environment, with the ids that the vault has for it."""

    def __init__(self, env, client, kind):
        self.env, self.client = env, client
        self.roots = Ledger(env.name, "texts")
        self.ledger = Ledger(env.name, "transliterations") if kind == "transliteration" else self.roots

    def ids(self, path, ledger) -> tuple[dict, bool]:
        """The ids of a note, and whether they have to be on this environment. The frontmatter has the ids of one
        environment, and another can have the same ones when its data is a copy."""
        entry = ledger.get(rel(path), {})
        if entry.get("text_id") or entry.get("edition_id"):
            return entry, True
        return frontmatter.ids(path), self.env.name == FRONTMATTER_ENV

    def record(self, item, gone=(), **ids):
        """Note the ids in the ledger and, on its environment, in the frontmatter."""
        self.ledger.entry(rel(item.path)).update(ids)
        self.ledger.save()
        if self.env.name == FRONTMATTER_ENV:
            if kept := frontmatter.write_ids(item.path, gone, **ids):
                return f"the frontmatter keeps another {' and '.join(kept)}"
        return None


# ------------------------------------------------------------------ read the vault

def collect(kind, paths):
    """The notes in these folders, or in those of the kind."""
    found = []
    for path in [Path(path).resolve() for path in paths] or folders(kind):
        found += sorted(path.rglob("*.md")) if path.is_dir() else [path]
    return [path for path in found if path.is_file() and not path.name.startswith(("._", "About ", "README"))]


def root_path(note) -> Path | None:
    """The note of the root text. The fields of a translation or commentary can have an id of the library instead."""
    for name in ("root_text", "transliteration_of", "translation_of", "commentary_of"):
        value = str(note.get(name) or "").strip().strip("'\"")
        if value and (name == "root_text" or re.search(r"/|\.md$|\[\[", value)):
            link = LINK.search(value)
            path = VAULT / (link[1] if link else value).strip()
            return path if path.suffix == ".md" else path.with_name(path.name + ".md")
    return None


def _build(kind, path, keep_edits) -> Item | None:
    """The note with its payload, or None when it is of another kind."""
    try:
        note = frontmatter.read(path)
    except (ValueError, yaml.YAMLError):
        return None
    file_type = str(note.get("file_type") or "").strip()
    is_phonetics = file_type == "edition" and note.get("lang_tag") in transliteration.READERS
    if file_type not in FILE_TYPES[kind] or (file_type == "edition" and is_phonetics != (kind == "transliteration")):
        return None
    item = Item(kind, path)
    if kind != "text":
        item.root_path = root_path(note)
        if not item.root_path or not item.root_path.is_file():
            item.flags["blocked"] = "it doesn't name the note of its root text"
            return item
    try:
        if kind == "transliteration":
            item.payload = transliteration.build(path, item.root_path, keep_edits)
        else:
            item.payload = payloads.build(path, kind, keep_edits)
    except payloads.BuildError as error:
        item.flags["blocked"] = str(error)
        return item
    item.segments = from_payload(item.payload["edition"])
    return item


def _load_root(library, path) -> Root:
    try:
        in_note = references(from_payload(payloads.build(path, "text")["edition"]))
    except payloads.BuildError:
        in_note = None
    ids, _ = library.ids(path, library.roots)
    text = ids.get("text_id") and library.client.find(f"/v2/texts/{ids['text_id']}")
    if not text or ids.get("edition_id") not in text["editions"]:
        return Root(None, None, in_note)
    return Root(text["id"], ids["edition_id"], in_note, references(library.client.segments(ids["edition_id"])))


# ------------------------------------------------------------------ compare

def assess_all(kind, paths, library, keep_edits=False) -> list[Item]:
    with ThreadPoolExecutor(4) as executor:
        built = executor.map(lambda path: _build(kind, path, keep_edits), collect(kind, paths))
        items = [item for item in built if item]
        root_paths = sorted({item.root_path for item in items if not item.flags and item.root_path})
        roots = dict(zip(root_paths, executor.map(partial(_load_root, library), root_paths)))
    with ThreadPoolExecutor(8) as executor:
        list(executor.map(lambda item: _assess(item, roots.get(item.root_path), library), items))
    return items


def _assess(item, root, library):
    if item.flags:
        return
    item.root = root
    if root and not root.edition_id:
        item.flags["root-not-on-env"] = f"{item.root_path.stem} isn't on {library.env.name}"
        return
    find = _find_transliteration if item.kind == "transliteration" else _find_text
    if find(item, library):
        _compare_edition(item, library)
    if not item.flags:
        item.flags["ok"] = ""


def _find_transliteration(item, library) -> bool:
    """Find the edition, and compare its details. Returns whether to compare the rest."""
    item.text_id = item.root.text_id
    if item.root.in_note != item.root.on_library:
        item.flags["root-outdated"] = "the root text has other blocks on the library than in its note"
        return False
    metadata = item.payload["edition"]["metadata"]
    editions = library.client.get(f"/v2/texts/{item.text_id}/editions", type="transliteration")
    ids, certain = library.ids(item.path, library.ledger)
    live = next((edition for edition in editions if edition["id"] == ids.get("edition_id")), None)
    if live:
        item.edition_id = live["id"]
        item.fields = differences(live, metadata)
        if item.fields:
            item.flags["details-changed"] = ", ".join(item.fields)
        return True
    if ids.get("edition_id") and certain:
        item.flags["gone"] = f"the root text has no transliteration {ids['edition_id']}"
        return False
    for edition in editions:
        if all(edition[name] == metadata.get(name) for name in ("phonetics_for", "source")):
            if Changes(library.client.segments(edition["id"]), item.segments):
                item.flags["twin"] = f"edition {edition['id']} is for the same readers, from the same source"
            else:
                item.flags = {"unrecorded": f"edition {edition['id']} is the same"}
                item.edition_id = edition["id"]
                break
    if not item.flags:
        item.flags["new"] = ""
    return False


def _find_text(item, library) -> bool:
    """Find the text, and compare its details. Returns whether to compare the edition."""
    flags, client, details = item.flags, library.client, dict(item.payload["text"])
    if item.kind in ROOT_FIELDS:
        _find_pairs(item)
    ids, certain = library.ids(item.path, library.ledger)
    text = ids.get("text_id") and client.find(f"/v2/texts/{ids['text_id']}")
    if not text:
        if ids.get("text_id") and certain:
            flags["gone"] = f"text {ids['text_id']}"
            return False
        language = details["language"]
        title = details["title"][language]
        found = client.get("/v2/texts", title=title, language=language, limit=100)["items"]
        text = next((text for text in found if text["title"].get(language) == title), None)
        if not text:
            flags["new"] = ""
            return False
        if text["editions"]:
            flags["title-taken"] = f"text {text['id']} has this title"
            return False
        ids = {}
    item.text_id, item.edition_id = text["id"], ids.get("edition_id")
    if item.kind in ROOT_FIELDS and text[ROOT_FIELDS[item.kind]] != item.root.text_id:
        flags["link-differs"] = f"text {text['id']} isn't a {item.kind} of {item.root.text_id}"
        return False
    if not text["editions"]:
        flags["edition-missing"] = f"text {text['id']} has no edition"
        return False
    if item.edition_id not in text["editions"]:
        flags["gone"] = f"text {text['id']} has no edition {item.edition_id}"
        return False

    categories, tags = details.pop("category_ids", []), details.pop("tag_ids", [])
    item.links = [f"categories/{id}" for id in categories if id not in text["category_ids"]]
    item.links += [f"tags/{id}" for id in tags if id not in text["tag_ids"]]
    item.extra_tags = [id for id in text["tag_ids"] if tags and id not in tags]
    item.fields = differences(text, details)
    if item.fields or item.links:
        flags["details-changed"] = ", ".join([*item.fields, *item.links])
    if item.extra_tags:
        flags["tags-extra"] = ", ".join(item.extra_tags)
    return True


def _find_pairs(item):
    """The segments of the note and of the root that belong together: those of its transclusions or, without any, those
    with the same block ids."""
    root, own = item.root, references(item.segments)
    item.pairs = [
        (pair["source_segment_reference"], pair["target_segment_reference"]) for pair in item.payload["alignment"]
    ]
    if not item.pairs and item.kind == "translation" and own == root.in_note:
        item.pairs = list(zip(own, own))
    unknown = [reference for _, reference in item.pairs if reference not in root.on_library]
    problem = None
    if root.in_note is None:
        problem = "the note of the root text has an error"
    elif root.in_note != root.on_library:
        problem = "update the root text first: it has other blocks on the library than in its note"
    elif not item.pairs:
        problem = "it has no transclusions of the root, and other block ids"
    elif unknown:
        problem = f"the root text has no {', '.join(f'^{reference}' for reference in unknown[:6])}"
    if problem:
        item.pairs = []
        item.flags["alignment-blocked"] = problem


def _compare_edition(item, library):
    client, flags = library.client, item.flags
    live = client.segments(item.edition_id)
    if not live:
        flags["gone"] = f"the segments of edition {item.edition_id}"
        return
    item.changes = Changes(live, item.segments)
    toc_ids = []
    if item.changes:
        flags["segments-differ"] = str(item.changes)
    else:
        for kind, path in ANNOTATIONS.items():
            annotations = client.get(f"/v2/editions/{item.edition_id}/{path}")
            there, wanted = ({_plain(annotation) for annotation in side} for side in (annotations, item.payload[kind]))
            if there != wanted:
                state = "missing" if not there else "differs" if wanted else "extra"
                flags[f"{kind}-{state}"] = f"{len(wanted)} in the note, {len(there)} on the library"
            if kind == "toc":
                toc_ids = [annotation["id"] for annotation in annotations]
    if item.kind in ROOT_FIELDS:
        _compare_alignment(item, library)
    if library.env.name == FRONTMATTER_ENV:
        _compare_ids(item, library, toc_ids)


def _plain(annotation) -> str:
    """An annotation without what only the library knows about it."""
    def strip(value):
        if isinstance(value, list):
            return [strip(part) for part in value]
        if isinstance(value, dict):
            filled = {name: part for name, part in value.items() if name not in ONLY_THERE and part not in (None, [])}
            return {name: strip(part) for name, part in filled.items()}
        return value
    return json.dumps(strip(annotation), sort_keys=True)


def _compare_alignment(item, library):
    client = library.client
    item.alignment = find_alignment(client, item.edition_id, item.root.edition_id)
    if not item.pairs:
        return
    if not item.alignment:
        item.flags["alignment-missing"] = f"{len(item.pairs)} pairs in the note"
    elif item.alignment["source_edition_id"] == item.root.edition_id:
        item.flags["alignment-reversed"] = "the root has to be the target"
    else:
        there = {
            (pair["source_segment"]["reference"], pair["target_segment"]["reference"])
            for pair in client.pages(alignment_path(item.alignment))
        }
        if there != set(item.pairs):
            item.flags["alignment-differs"] = f"{len(set(item.pairs) - there)} pairs missing, " \
                                              f"{len(there - set(item.pairs))} others on the library"


def find_alignment(client, edition_id, root_id) -> dict | None:
    """The alignment of an edition with the one of its root, in either direction."""
    alignments = client.get(f"/v2/segmentations/{client.segmentation_id(edition_id)}/alignments")
    return next((a for a in alignments if root_id in (a["source_edition_id"], a["target_edition_id"])), None)


def alignment_path(alignment) -> str:
    return f"/v2/segmentations/{alignment['source_segmentation_id']}/alignments/{alignment['target_segmentation_id']}"


def _compare_ids(item, library, toc_ids):
    """Find the ids in the frontmatter that were replaced on the library."""
    live = {"edition_id": item.edition_id}
    if item.kind != "transliteration":
        live["text_id"] = item.text_id
    if len(toc_ids) == 1:
        live["toc_id"] = toc_ids[0]
    note = frontmatter.ids(item.path)
    for name, new in live.items():
        old = note.get(name, new)
        if old != new and library.client.find(f"{ID_PATHS[name]}/{old}"):
            item.flags["ids-differ"] = f"{name} {old} in the frontmatter, {new} in the ledger"
        elif old != new:
            item.stale_ids[name] = old, new
    if item.stale_ids:
        item.flags["ids-stale"] = ", ".join(f"{name} {old} is {new} now" for name, (old, new) in item.stale_ids.items())


# ------------------------------------------------------------------ change

def push(item, library, only) -> list[Step]:
    """Create what is missing."""
    flags, payload = item.flags, item.payload
    if "unrecorded" in flags:
        return [Step(f"note the id of edition {item.edition_id}",
                     partial(library.record, item, edition_id=item.edition_id))]
    steps = []
    creates_text = "new" in flags and item.kind != "transliteration"
    creates_edition = "new" in flags or "edition-missing" in flags
    if creates_edition:
        needed = {"text", "edition"} if creates_text else {"edition"}
        if not needed <= only:
            raise Impossible(f"it isn't on {library.env.name} yet, so --only needs {','.join(sorted(needed))}")
        if creates_text:
            steps.append(Step("POST /v2/texts", partial(_post_text, item, library)))
        text = "TEXT" if creates_text else item.text_id
        steps.append(Step(f"POST /v2/texts/{text}/editions  ({len(item.segments)} segments)",
                          partial(_post_edition, item, library)))
    for kind in ANNOTATIONS:
        if kind in only and payload[kind] and (creates_edition or f"{kind}-missing" in flags):
            steps.append(_sync_step(item, library, kind, payload[kind]))
    if "alignment" in only and item.kind in ROOT_FIELDS and (creates_edition or "alignment-missing" in flags):
        if "alignment-blocked" in flags:
            raise Impossible(f"alignment-blocked: {flags['alignment-blocked']}")
        steps.append(_alignment_step(item, library))
    return steps


def update(item, library, only) -> list[Step]:
    """Change what differs."""
    flags, steps = item.flags, []
    changes_segments = "segments" in only and "segments-differ" in flags
    if "segments-differ" in flags and not changes_segments and only & {*ANNOTATIONS, "alignment"}:
        raise Impossible("update its segments first")
    if "details" in only and "details-changed" in flags:
        path = f"/v2/editions/{item.edition_id}" if item.kind == "transliteration" else f"/v2/texts/{item.text_id}"
        if item.fields:
            steps.append(Step(f"PATCH {path}  ({', '.join(item.fields)})",
                              partial(_call, library, "PATCH", path, item.fields)))
        steps += [Step(f"PUT {path}/{link}", partial(_call, library, "PUT", f"{path}/{link}")) for link in item.links]
    if changes_segments:
        steps.append(Step(f"change the segments of edition {item.edition_id}  ({item.changes})",
                          partial(_update_segments, item, library), item.changes.details(),
                          removes=None in item.changes.gone.values()))
    for kind in ANNOTATIONS:
        if kind in only and (f"{kind}-differs" in flags or changes_segments and item.payload[kind]):
            steps.append(_sync_step(item, library, kind, item.payload[kind]))
    if "alignment" in only and ({"alignment-differs", "alignment-reversed"} & flags.keys()
                                or changes_segments and item.pairs):
        steps.append(_alignment_step(item, library))
    if "ids" in only and item.stale_ids:
        steps.append(Step(f"write the ids in the frontmatter  ({flags['ids-stale']})",
                          partial(_write_ids, item, library)))
    return steps


def delete(item, library, only) -> list[Step]:
    """Delete what is named in `only`, and for tags those that the note doesn't have."""
    if not item.edition_id:
        raise Impossible(f"it isn't on {library.env.name}")
    steps = []
    if "tags" in only:
        for id in item.extra_tags:
            path = f"/v2/texts/{item.text_id}/tags/{id}"
            steps.append(Step(f"DELETE {path}", partial(_call, library, "DELETE", path), removes=True))
    for kind, path in ANNOTATIONS.items():
        if kind in only and library.client.get(f"/v2/editions/{item.edition_id}/{path}"):
            steps.append(_sync_step(item, library, kind, []))
    if "alignment" in only and item.alignment:
        path = alignment_path(item.alignment)
        steps.append(Step(f"DELETE {path}", partial(_call, library, "DELETE", path)))
    return steps


def _call(library, method, path, body=None):
    library.client.call(method, path, body)


def _post_text(item, library):
    body = dict(item.payload["text"])
    if item.kind in ROOT_FIELDS:
        body[ROOT_FIELDS[item.kind]] = item.root.text_id
    item.text_id = library.client.call("POST", "/v2/texts", body)["id"]
    return library.record(item, text_id=item.text_id)


def _post_edition(item, library):
    body, ids = dict(item.payload["edition"]), {"text_id": item.text_id}
    if item.kind == "transliteration":
        body["transliteration_of"] = {"edition_id": item.root.edition_id}
        ids = {}
    item.edition_id = library.client.call("POST", f"/v2/texts/{item.text_id}/editions", body)["id"]
    return library.record(item, **ids, edition_id=item.edition_id)


def _sync_step(item, library, kind, wanted):
    return Step(f"sync the {kind}  ({len(wanted)} in the note)" if wanted else f"delete the {kind}",
                partial(_sync, item, library, kind, wanted))


def _sync(item, library, kind, wanted):
    """Delete the annotations that aren't wanted, and add the missing ones."""
    client, path, gone = library.client, ANNOTATIONS[kind], []
    missing = {_plain(annotation): annotation for annotation in wanted}
    for annotation in client.get(f"/v2/editions/{item.edition_id}/{path}"):
        if not missing.pop(_plain(annotation), None):
            client.call("DELETE", f"/v2/{path}/{annotation['id']}")
            gone.append(annotation["id"])
    body = list(missing.values())
    if body and kind == "toc":
        toc = client.call("POST", f"/v2/editions/{item.edition_id}/{path}", body[0])
        return library.record(item, gone, toc_id=toc["id"])
    if body:
        client.call("POST", f"/v2/editions/{item.edition_id}/{path}", body)
    return None


def _alignment_step(item, library):
    return Step(f"align it with the root text  ({len(item.pairs)} pairs)", partial(_align, item, library))


def _align(item, library):
    client = library.client
    source, target = client.segmentation_id(item.edition_id), client.segmentation_id(item.root.edition_id)
    client.call("PUT", f"/v2/segmentations/{source}/alignments/{target}", {"alignments": [
        {"source_segment_reference": own, "target_segment_reference": root} for own, root in item.pairs
    ]})
    if item.alignment and item.alignment["source_edition_id"] == item.root.edition_id:
        client.call("DELETE", alignment_path(item.alignment))
    return library.record(item, aligned_to_edition_id=item.root.edition_id)


def _update_segments(item, library):
    """Everything outside the library that points at a segment needs to know what became of it, so the ids are written
    down before they are gone."""
    result = None
    if item.changes.gone:
        file = REPORTS / library.env.name / "segment-id-maps" / f"{item.title}.json"
        known = json.loads(file.read_text(encoding="utf-8"))["segment"] if file.is_file() else []
        ids = {entry["old_segment_id"]: entry["new_segment_id"] for entry in known}
        gone = {old: new or "deleted" for old, new in item.changes.gone.items()}
        ids = {old: gone.get(new, new) for old, new in ids.items()} | gone
        entries = [{"old_segment_id": old, "new_segment_id": new} for old, new in ids.items()]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"segment": entries}, indent=1) + "\n", encoding="utf-8")
        result = f"the ids that are gone: {rel(file)}"
    item.changes.send(library.client, item.edition_id, is_transliteration=item.kind == "transliteration")
    return result


def _write_ids(item, library):
    old, new = zip(*item.stale_ids.values())
    return library.record(item, old, **dict(zip(item.stale_ids, new)))
