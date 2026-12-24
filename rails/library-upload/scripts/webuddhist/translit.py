"""Transliterations: phonetics of a root text, stored as an edition of that same text.

The library (API 2.16) keeps a transliteration as an edition of type `transliteration`
inside the root's text. It has a `script` (ISO 15924), a `phonetics_for` (who reads it) and
`transliteration_of` (the root edition it renders); each of its segments carries the
reference of the root segment it renders. It has no title, licence, category or credits of
its own: those are the root text's.

A note is one file per root text (`root_text:`) with the root's block ids. Its `lang_tag`
says which kind it is (KINDS). What is sent is built by the vault's own linter and parser
from a temporary copy; the note itself is never changed except for its ids. Left out:
  * transclusions of the root;
  * a segment that holds only an editorial note, <small>[Ed: …]</small>: there is no
    transliteration to send, so that root segment simply has none;
  * the asterisks of *emphasis* (Markdown, not text).
Commands: status, push, replace, verify, and delete --only edition. `replace` brings a sent transliteration up to its note
(developer only): segment map + snapshot -> DELETE segmentation -> PATCH content -> POST
segmentation -> yigchungs -> confirm. The edition id never changes. When only the root changed
and the transliteration still equals its note, `replace` just confirms it. A segment may only name a
segment the root has, and the library refuses to re-segment a root that has transliterations at all.

Delete and create again (developer only; SKILL.md, "Re-segmenting a root that has transliterations"):
`delete --only edition` saves an edition (ids, content, segments, yigchungs) to the ledger, then deletes
it; the root can then be re-segmented; `push` creates the edition again, with a NEW edition id, and writes
two maps: old -> new edition id and old -> new segment ids.
"""
from __future__ import annotations

import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import frontmatter as FM
from . import payloads, segmap
from . import text as T
from .api import ApiError, items
from .plan import NotePlan, Step
from .vault import FRONTMATTER_ENV, LEDGERS, REPORTS, rel

KINDS = {"bo-phonetics": ("Latn", "en"), "bo-phonetics-zh": ("Hans", "zh")}   # lang_tag -> (script, phonetics_for)
FIX = {
    "new": "push", "yigchungs-missing": "push --only yigchungs",
    "root-not-on-env": "push the root text to this environment first",
    "unrecorded": "push (records the id of the edition already there; no second one is made)",
    "differs": "replace (developer only)",
    "stale": "replace (developer only): the root's content changed after this was made",
    "unfinished": "replace again: it resumes where it stopped",
    "twin-unclear": "check by hand: never push, it could make a second copy",
    "gone": "check by hand (verify)", "blocked": "fix the note",
    "waiting-for-root": "re-segment the root (text replace), then push: the phonetics are missing until then",
    "maps-missing": "push (created again, but the old -> new id maps are not written yet)",
}
NO_WRITE = ("blocked", "waiting-for-root", "gone", "root-not-on-env", "differs", "stale", "twin-unclear", "unfinished")
NO_REPLACE = ("blocked", "waiting-for-root", "gone", "root-not-on-env", "twin-unclear", "unrecorded", "new")
ED_ONLY = re.compile(r"^[ \t]*<small>\[Ed:[^\]]*\]</small>[ \t]*\^[\w-]+[ \t]*$", re.M)
TRANSCLUSION = re.compile(r"^[ \t]*!\[\[[^\]]*\]\][ \t]*$", re.M)
EMPHASIS = re.compile(r"(?<!\*)\*(?!\*)([^*\n]+)\*(?!\*)")


@dataclass
class Item:
    path: Path
    key: str
    fm: dict = field(default_factory=dict)
    flags: dict = field(default_factory=dict)
    ids: dict = field(default_factory=dict)
    script: str = ""
    reader: str = ""
    root_path: Path | None = None
    root_ids: tuple | None = None            # (text_id, edition_id) of the root on this env
    body: dict = field(default_factory=dict)  # POST /v2/texts/{id}/editions
    yigchungs: list = field(default_factory=list)
    left_out: int = 0                        # segments with only an editorial note
    live_content: str | None = None          # read only when the note differs or is unfinished
    live_segs: list | None = None

    # What text.py's re-segmentation steps read, so both kinds share one tested sequence.
    @property
    def kind(self):
        return "transliteration"

    @property
    def edition_id(self):
        return self.ids.get("edition_id")

    @property
    def text_id(self):
        return self.root_ids[0] if self.root_ids else self.ids.get("text_id")

    @property
    def p(self):
        return {"edition": {"content": self.body["content"], "segmentation": self.body["segmentation"]},
                "yigchungs": self.yigchungs}

    @property
    def link(self):
        return f"[[{Path(self.key).with_suffix('').as_posix()}|{self.path.stem}]]"

    @property
    def title(self):
        return self.path.stem

    @property
    def segments(self):
        return self.body["segmentation"]["segments"]


def build(path) -> Item | None:
    path = Path(path).resolve()
    it = Item(path=path, key=rel(path))
    try:
        it.fm = FM.read(path)
    except Exception:  # noqa: BLE001
        return None
    if it.fm.get("lang_tag") not in KINDS or it.fm.get("file_type") != "edition":
        return None
    it.script, it.reader = KINDS[it.fm["lang_tag"]]
    it.root_path = T._root_note(it.fm)
    if not it.root_path or not it.root_path.is_file():
        it.flags["blocked"] = f"root_text {it.fm.get('root_text')!r} does not point at a note"
        return it
    root = FM.read(it.root_path)
    raw = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    text = raw[raw.index("\n---", 3) + 4:]
    text, it.left_out = ED_ONLY.subn("", text)
    text = EMPHASIS.sub(r"\1", TRANSCLUSION.sub("", text))
    tmp_fm = {"title": path.stem, "language": {"en": "English", "zh": "Chinese"}[it.reader], "lang_tag": it.reader,
              "file_type": "root-text", "verse_id_format": it.fm.get("verse_id_format"),
              "category_id": root.get("category_id"), "license": root.get("license"), "source": root.get("source")}
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / path.name
        tmp.write_text("---\n" + yaml.safe_dump(tmp_fm, allow_unicode=True) + "---\n" + text, encoding="utf-8")
        try:
            p = payloads.build(tmp, "text", note=path)
        except payloads.BuildError as exc:
            it.flags["blocked"] = str(exc)
            return it
    ed = p["edition"]
    if re.search(r"\[Ed:|</?small|!\[\[|\*", ed["content"]):
        it.flags["blocked"] = "an editorial note or markup would be sent as text"
        return it
    it.yigchungs = p["yigchungs"]
    it.body = {"metadata": {"type": "transliteration", "script": it.script, "phonetics_for": it.reader,
                            "source": root.get("source")},
               "content": ed["content"], "segmentation": ed["segmentation"]}
    return it


def _same(it, ctx, eid):
    """True when edition `eid` holds exactly this note's content and segments."""
    c = ctx.client
    return (c.get(f"/v2/editions/{eid}/content") == it.body["content"]
            and T._shape(T._segments(c, eid))[:2] == T._shape(it.segments)[:2])


def _assess(it: Item, ctx):
    f, c = it.flags, ctx.client
    if "blocked" in f:
        return
    root_ledger = ctx.root_ledger.get(rel(it.root_path)) or {}
    rids = root_ledger if root_ledger.get("text_id") else (
        FM.ids(it.root_path) if ctx.env.name == FRONTMATTER_ENV else {})
    tid, reid = rids.get("text_id"), rids.get("edition_id")
    if not tid or not reid or reid not in ((c.get_or_none(f"/v2/texts/{tid}") or {}).get("editions") or []):
        f["root-not-on-env"] = f"root {it.root_path.stem} is not on {ctx.env.name}"
        return
    it.root_ids = (tid, reid)
    rec = (ctx.ledger.get(it.key) or {}).get("recreating") or {}
    root_refs = {str(x.get("reference")) for x in T._segments(c, reid)}
    unknown = [s["reference"] for s in it.segments if s["reference"] not in root_refs]
    if unknown:
        if rec.get("deleted"):
            f["waiting-for-root"] = (f"edition {rec['old_edition_id']} is deleted, and the root there is still the "
                                     f"older version (it lacks {', '.join(unknown[:6])})")
        else:
            f["blocked"] = (f"segment(s) {', '.join(unknown[:6])} are not in the root's edition "
                            "(the root text there is an older version)")
        return
    it.ids = dict(ctx.ledger.get(it.key) or {})
    if not it.ids.get("edition_id") and ctx.env.name == FRONTMATTER_ENV and not rec.get("deleted"):
        it.ids = FM.ids(it.path)            # (after a delete the frontmatter still holds the deleted id)
    mine = [e for e in items(c.get(f"/v2/editions/{reid}/transliterations"))
            if e.get("script") == it.script and e.get("phonetics_for") == it.reader]
    eid = it.ids.get("edition_id")
    if not eid:
        # A POST can time out after the server has stored the edition: take that one up, never send twice.
        same = [e["id"] for e in mine if _same(it, ctx, e["id"])]
        if not mine:
            f["new"] = f"not on {ctx.env.name}" + (f" (edition {rec['old_edition_id']} was deleted to be created again)"
                                                   if rec.get("deleted") else "")
        elif len(mine) == 1 and same:
            it.ids = {"edition_id": same[0]}
            f["unrecorded"] = f"edition {same[0]} is on {ctx.env.name}, identical, but its id is not recorded"
            _check_yigchungs(it, ctx)
        else:
            f["twin-unclear"] = (f"the root already has {len(mine)} {it.script}/{it.reader} transliteration(s): "
                                 + ", ".join(e["id"] for e in mine))
        return
    live = next((e for e in mine if e["id"] == eid), None)
    if live is None:
        f["gone"] = f"edition {eid} is recorded but is not a {it.script}/{it.reader} transliteration of the root"
        return
    if not _same(it, ctx, eid):
        f["differs"] = "content or segments differ from the note's"
    if (live.get("transliteration_of") or {}).get("stale"):
        f["stale"] = "the root's content changed after this transliteration was made"
    saved = T._load_map(ctx, it)
    if (saved and saved.get("status") != "done") or (ctx.ledger.get(it.key) or {}).get("resegmenting"):
        f["unfinished"] = "a replace stopped partway"
    if "differs" in f or "unfinished" in f:
        it.live_content = c.get(f"/v2/editions/{eid}/content")
        it.live_segs = T._segments(c, eid)
    _check_yigchungs(it, ctx)
    if rec.get("deleted"):
        f["maps-missing"] = f"created again as {eid}; the maps from {rec['old_edition_id']} are not written yet"
    if not f:
        f["ok"] = ""


def _check_yigchungs(it, ctx):
    if it.yigchungs:
        live = items(ctx.client.get(f"/v2/editions/{it.ids['edition_id']}/yigchungs"))
        if T.ann_sets("yigchungs", live) != T.ann_sets("yigchungs", it.yigchungs):
            it.flags["yigchungs-missing" if not live else "differs"] = "small-print passages differ from the note's"


def assess_all(paths, ctx) -> list:
    with ThreadPoolExecutor(4) as ex:
        built = [x for x in ex.map(build, T.collect("transliteration", paths)) if x is not None]

    def one(it):
        try:
            _assess(it, ctx)
        except ApiError as exc:
            it.flags["gone"] = f"cannot read from {ctx.env.name}: {exc}"

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, built))
    return built


def _record(it, ctx, **ids):
    e = ctx.ledger.entry(it.key)
    e.update(ids)
    ctx.ledger.save()
    rec = e.get("recreating") or {}         # an id this tool deleted itself may be replaced by its successor
    gone = {"edition_id": {rec["old_edition_id"]}} if rec.get("deleted") else None
    if ctx.env.name == FRONTMATTER_ENV:
        try:
            done = FM.write_ids(it.path, supersedes=gone, **{k: v for k, v in ids.items() if k in FM.ID_KEYS})
        except ValueError as exc:
            return f" (frontmatter NOT updated: {exc})"
        return f" (frontmatter: {', '.join(done)} written)" if done else ""
    return ""


def _post(it, ctx):
    tid, reid = it.root_ids
    out = ctx.client.post(f"/v2/texts/{tid}/editions", {**it.body, "transliteration_of": {"edition_id": reid}},
                          timeout=300)
    it.ids["edition_id"] = out["id"]
    msg = _record(it, ctx, text_id=tid, edition_id=out["id"], aligned_to_edition_id=reid)
    if not _same(it, ctx, out["id"]):
        raise ApiError(f"edition {out['id']} was stored, but it reads back differently")
    listed = {e["id"] for e in items(ctx.client.get(f"/v2/editions/{reid}/transliterations"))}
    if out["id"] not in listed:
        raise ApiError(f"edition {out['id']} was stored, but the root does not list it")
    return f"edition {out['id']}, {len(it.segments)} segments read back, linked to the root" + msg


def _take_up(it, ctx):
    tid, reid = it.root_ids
    return f"edition {it.ids['edition_id']} taken up" + _record(
        it, ctx, text_id=tid, edition_id=it.ids["edition_id"], aligned_to_edition_id=reid)


def _post_yigchungs(it, ctx):
    eid = it.ids["edition_id"]
    ctx.client.post(f"/v2/editions/{eid}/yigchungs", it.yigchungs, timeout=300)
    back = items(ctx.client.get(f"/v2/editions/{eid}/yigchungs"))
    if T.ann_sets("yigchungs", back) != T.ann_sets("yigchungs", it.yigchungs):
        raise ApiError("yigchungs read back differ from what was sent")
    ctx.ledger.entry(it.key)["yigchungs_sent"] = time.strftime("%Y-%m-%d")
    ctx.ledger.save()
    return f"{len(back)} yigchungs read back"


# ------------------------------------------------------------------ delete and create again

def _saved_path(ctx, old_eid):
    return LEDGERS / ctx.env.name / "recreated-editions" / f"{old_eid}.json"


def _write_json(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def _save_edition(it, ctx, old):
    """Before the DELETE: everything the edition holds, read from the library. After it, this file is the
    only record of the old segment ids."""
    c = ctx.client
    doc = {"note": it.key, "env": ctx.env.name, "text_id": it.root_ids[0], "root_edition_id": it.root_ids[1],
           "old_edition_id": old, "date": time.strftime("%Y-%m-%d %H:%M"), "status": "saved",
           "edition": c.get(f"/v2/editions/{old}"), "content": c.get(f"/v2/editions/{old}/content"),
           "segments": T._segments(c, old), "yigchungs": items(c.get(f"/v2/editions/{old}/yigchungs"))}
    if not doc["segments"] or not all(s.get("id") for s in doc["segments"]):
        raise ApiError("the edition has no segments with ids to save: nothing deleted")
    path = _saved_path(ctx, old)
    _write_json(path, doc)
    if json.loads(path.read_text(encoding="utf-8")) != doc:
        raise ApiError("the saved copy reads back differently: nothing deleted")
    return f"{len(doc['segments'])} segments and their ids saved -> {rel(path)}"


def _delete_edition(it, ctx, old):
    c, e = ctx.client, ctx.ledger.entry(it.key)
    e["recreating"] = {"old_edition_id": old, "date": time.strftime("%Y-%m-%d")}
    ctx.ledger.save()
    c.delete(f"/v2/editions/{old}")
    if c.get_or_none(f"/v2/editions/{old}") is not None:
        raise ApiError(f"edition {old} is still there after DELETE")
    _mark_deleted(it, ctx, old)
    return f"edition {old} deleted"


def _mark_deleted(it, ctx, old):
    e = ctx.ledger.entry(it.key)
    e.setdefault("recreating", {"old_edition_id": old, "date": time.strftime("%Y-%m-%d")})["deleted"] = True
    e.pop("edition_id", None)
    e.setdefault("deleted", []).append({"what": f"edition {old}", "date": time.strftime("%Y-%m-%d")})
    ctx.ledger.save()
    return f"edition {old} is gone: recorded"


def _write_id_maps(it, ctx):
    """After the new edition is there: old -> new segment ids, and old -> new edition id."""
    e = ctx.ledger.entry(it.key)
    old, new = e["recreating"]["old_edition_id"], e["edition_id"]
    path = _saved_path(ctx, old)
    if not path.is_file():
        raise ApiError(f"{rel(path)} is missing: the old segment ids are not known on this computer")
    doc = json.loads(path.read_text(encoding="utf-8"))
    m = segmap.judge(doc["content"], segmap.segs(doc["segments"]), it.body["content"], segmap.segs(it.segments))
    got = segmap.fill_new_ids(m, T._segments(ctx.client, new))
    if got != len(m["new"]):
        raise ApiError(f"only {got} of {len(m['new'])} new segments matched by span")
    seg_map = T.write_segment_id_map(ctx.env.name, it.path.stem, {"edition_id": new, **segmap.serialise(m)})
    ed_map = REPORTS / ctx.env.name / "edition-id-maps" / f"{it.path.stem}.json"
    _write_json(ed_map, {"text": [{"old_edition_id": old, "new_edition_id": new}]})
    doc.update(status="done", new_edition_id=new, map=segmap.serialise(m))
    _write_json(path, doc)
    e.setdefault("recreated", []).append({"old_edition_id": old, "new_edition_id": new,
                                          "date": time.strftime("%Y-%m-%d")})
    e.pop("recreating")
    ctx.ledger.save()
    return f"{m['summary']}; segment id map {rel(seg_map)}; edition id map {rel(ed_map)}"


def _root_needs_reseg(root_path, ctx):
    """Why the root must be re-segmented, or None. Read-only."""
    rctx = T.Ctx(env=ctx.env, client=ctx.client, ledger=ctx.root_ledger)
    got = T.assess_all("text", [root_path], rctx, progress=False)
    f = got[0].flags if got else {}
    if "content-patchable" in f:
        return None
    return next((f"{k}: {f[k]}" for k in ("resegment-needed", "refs-renumbered") if k in f), None)


def _delete_problem(it, ctx, named, roots):
    """-> (old edition id, why it cannot be deleted or None, already gone?)."""
    if not ctx.dev:
        return None, ("only a developer may delete a transliteration edition (--dev): it gets a new edition id "
                      "when it is created again, and whatever stores the old one must be moved with the map"), False
    if "body" not in vars(it) or not it.body:
        return None, f"blocked: {it.flags.get('blocked')}", False
    if not it.root_ids:
        return None, f"root-not-on-env: {it.flags.get('root-not-on-env')}", False
    entry = ctx.ledger.get(it.key) or {}
    rec = entry.get("recreating") or {}
    if rec.get("deleted"):
        return None, f"already deleted ({rec['old_edition_id']}): re-segment the root, then `transliteration push`", False
    old = rec.get("old_edition_id") or _known_id(it, ctx)
    if not old:
        return None, f"no edition of this note is recorded on {ctx.env.name}", False
    live = items(ctx.client.get(f"/v2/editions/{it.root_ids[1]}/transliterations"))
    mine = next((e for e in live if e["id"] == old), None)
    if mine is None:
        if rec and ctx.client.get_or_none(f"/v2/editions/{old}") is None and _saved_path(ctx, old).is_file():
            return old, None, True              # the DELETE went through, but the run stopped before recording it
        return old, f"edition {old} is recorded but the root does not list it: check by hand", False
    if (mine.get("script"), mine.get("phonetics_for")) != (it.script, it.reader):
        return old, f"edition {old} is {mine.get('script')}/{mine.get('phonetics_for')}, not this note's kind", False
    root_note = set(T._root_refs(it.root_path) or ())
    unknown = [s["reference"] for s in it.segments if s["reference"] not in root_note]
    if unknown:
        return old, (f"segment(s) {', '.join(unknown[:6])} are not in the root note: it could not be created again. "
                     "Fix the note first"), False
    others = [e["id"] for e in live if e["id"] not in named]
    if others:
        return old, (f"the root has other transliteration editions ({', '.join(others)}): they would still block the "
                     "root. Name the notes of all of them in one run"), False
    if it.root_path not in roots:
        roots[it.root_path] = _root_needs_reseg(it.root_path, ctx)
    if not roots[it.root_path]:
        return old, ("the root does not need a re-segmentation there, so nothing has to be deleted: "
                     "use `transliteration replace`"), False
    recs = items(ctx.client.get(f"/v2/editions/{old}/recordings"))
    if recs:
        return old, f"{len(recs)} recording(s) follow this edition: they would have to go first. Not covered", False
    if items(ctx.client.get(f"/v2/editions/{old}/alignments")):
        return old, "this edition has alignments, which would be lost: not covered", False
    return old, None, False


def _known_id(it, ctx):
    eid = (ctx.ledger.get(it.key) or {}).get("edition_id")
    return eid or (FM.ids(it.path).get("edition_id") if ctx.env.name == FRONTMATTER_ENV else None)


def plan_delete(states, ctx, only):
    """`delete --only edition`: the first half of delete-and-create-again (developer only)."""
    if only != {"edition"}:
        raise SystemExit("transliteration delete: only `--only edition`")
    named, roots, plans = {_known_id(it, ctx) for it in states} - {None}, {}, []
    for it in states:
        p = NotePlan(title=it.title, link=it.link)
        old, p.problem, gone = _delete_problem(it, ctx, named, roots)
        if gone:
            p.steps.append(Step(f"record that edition {old} is deleted  (nothing is sent)",
                                lambda it=it, old=old: _mark_deleted(it, ctx, old)))
        elif not p.problem:
            p.steps.append(Step(f"save edition {old}  (content, segments with their ids, yigchungs)",
                                lambda it=it, old=old: _save_edition(it, ctx, old)))
            p.steps.append(Step(f"DELETE /v2/editions/{old}  (created again later by `push`, with a NEW edition id; "
                                f"root {roots[it.root_path]})",
                                lambda it=it, old=old: _delete_edition(it, ctx, old)))
        plans.append(p)
    # All of a root's editions or none: one left behind would still block the root.
    bad = {it.root_path for it, p in zip(states, plans)
           if p.problem and not p.problem.startswith("already deleted")}
    for it, p in zip(states, plans):
        if it.root_path in bad and not p.problem:
            p.steps, p.problem = [], "another transliteration of the same root cannot be deleted (see its reason)"
    return plans


def plan_push(states, ctx, only):
    plans = []
    for it in states:
        f, p = it.flags, NotePlan(title=it.title, link=it.link)
        bad = next((k for k in NO_WRITE if k in f), None)
        if bad:
            p.problem = f"{bad}: {f[bad]}"
            plans.append(p)
            continue
        if "new" in f and "edition" in only:
            note = f"; {it.left_out} without {'phonetics' if it.reader == 'en' else 'transliteration'} left out" \
                if it.left_out else ""
            p.steps.append(Step(f"POST /v2/texts/{it.root_ids[0]}/editions  (transliteration {it.script} for "
                                f"{it.reader}, {len(it.body['content'])} chars, {len(it.segments)} segments{note})",
                                lambda it=it: _post(it, ctx)))
        if "unrecorded" in f and "edition" in only:
            p.steps.append(Step(f"record edition {it.ids['edition_id']}  (already on {ctx.env.name}; nothing is sent)",
                                lambda it=it: _take_up(it, ctx)))
        if it.yigchungs and "yigchungs" in only and ("yigchungs-missing" in f or ("new" in f and "edition" in only)):
            p.steps.append(Step(f"POST /v2/editions/<edition>/yigchungs  ({len(it.yigchungs)})",
                                lambda it=it: _post_yigchungs(it, ctx)))
        if "edition" in only and ((ctx.ledger.get(it.key) or {}).get("recreating") or {}).get("deleted"):
            p.steps.append(Step("write the id maps  (old -> new segment ids, old -> new edition id; nothing is sent)",
                                lambda it=it: _write_id_maps(it, ctx)))
        if p.steps:
            plans.append(p)
    return plans


def _confirm(it, ctx):
    """Tell the library that this transliteration matches the root as it is now."""
    eid = it.ids["edition_id"]
    ctx.client.post(f"/v2/editions/{eid}/transliteration/confirm", None)
    live = next((e for e in items(ctx.client.get(f"/v2/editions/{it.root_ids[1]}/transliterations"))
                 if e["id"] == eid), None)
    if live is None or (live.get("transliteration_of") or {}).get("stale"):
        raise ApiError("confirmed, but the library still lists it as out of date")
    return "the library lists it as matching the root"


def plan_replace(states, ctx):
    """Bring sent transliterations up to their notes, with text.py's re-segmentation steps (Rule 5)."""
    plans = []
    for it in states:
        f, p = it.flags, NotePlan(title=it.title, link=it.link)
        bad = next((k for k in NO_REPLACE if k in f), None)
        change = "differs" in f or "unfinished" in f
        if not bad and not change and "stale" not in f:
            continue
        if bad:
            p.problem = f"{bad}: {f[bad]}"
        elif not ctx.dev:
            p.problem = ("only a developer may replace a sent transliteration (--dev): "
                         + ("every segment gets a new id" if change else
                            "confirming it says that it still matches the changed root"))
        else:
            eid = it.edition_id
            if change:
                m = T.segment_map(it) if it.live_segs else None
                p.steps.append(Step("segment map + snapshot  ("
                                    + (m["summary"] if m else "no live segmentation: the saved map is used") + ")",
                                    lambda it=it: T._map_snapshot(it, ctx)))
                if it.live_segs:
                    p.steps.append(Step(f"DELETE /v2/editions/{eid}/segmentation  ({len(it.live_segs)} segments)",
                                        lambda it=it: T._reseg_delete(it, ctx)))
                p.steps.append(Step(f"PATCH /v2/editions/{eid}/content  (one REPLACE of the whole content, if it "
                                    f"differs)", lambda it=it: T._reseg_content(it, ctx)))
                p.steps.append(Step(f"POST /v2/editions/{eid}/segmentation  ({len(it.segments)} segments)",
                                    lambda it=it: T._reseg_post(it, ctx)))
                p.steps.append(Step("record the new segment ids in the map (old id -> new id)",
                                    lambda it=it: T._map_new_ids(it, ctx)))
                p.steps.append(Step("PUT every dropped alignment again, if there was one",
                                    lambda it=it: T._map_alignments(it, ctx)))
                p.steps.append(Step(f"sync yigchungs on {eid}", lambda it=it: T._sync_annotations(it, ctx, "yigchungs")))
            p.steps.append(Step(f"POST /v2/editions/{eid}/transliteration/confirm", lambda it=it: _confirm(it, ctx)))
        plans.append(p)
    return plans


def verify(states, ctx) -> list:
    return [(it, [f"{k}: {v}" for k, v in it.flags.items() if k != "ok"]) for it in states]
