#!/usr/bin/env python3
"""Find spacing errors in a published edition, and fix the ones that a person approves.

Readers see the edition on the library, so that is what gets scanned. Every hit goes into a mapping file, and only the
approved ones are sent, one segment at a time. Segments keep their ids, references, alignments and tags.

    scan    <note> --env <dev|testing|prod>   read the edition, and write the mapping
    add     <map> --segment R --line N --original X --proposed Y
    decide  <map> --approve/--reject/--set
    apply   <map> [--yes] [--confirm prod]    send the approved fixes of the text
    verify  <map>                             check every fix on the library
    note    <map> [--file F] [--write]        make the approved fixes in a vault note
    report  <map>                             write the review table again

`apply` and `note` only print what they would do without --yes and --write.

Run it from the vault root. It uses the environments and API keys of the library-upload skill, which has to be installed
next to this one.
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import json
import os
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR.parent / "library-upload" / "scripts"))
from webuddhist import envs, text  # noqa: E402
from webuddhist.api import ApiError, Client  # noqa: E402
from webuddhist.vault import VAULT, rel  # noqa: E402

OUT_DIR = VAULT / "0-INBOX" / "temp" / "edition-spacing-fix"
ALLOWLIST = SKILL_DIR / "references" / "allowlist.txt"
DICT_PATHS = ("/usr/share/dict/words", "/usr/dict/words")

# Function words: a run-together word with one of these on either side is
# almost always two words ("ofthe", "mindto", "upholdit").
FUNC = set("""a i an the of to in on at by for from with as and or nor but so yet
my me mine you your yours us our we he him his she her it its they them their
is are was were be been am do does did has have had not no all this that these
those who whom whose which what when where may let can will shall such very
into onto upon over under through every each any some own one how why then than
there here now also only even just like if till until""".split())

PUNCT_NEEDS_SPACE = ",;:!?"
EM_DASH = "—"
ODD_SPACE = {"\u00a0": "NO-BREAK SPACE", "\t": "TAB", "\u200b": "ZERO WIDTH SPACE",
             "\u2009": "THIN SPACE", "\u202f": "NARROW NO-BREAK SPACE", "\ufeff": "BOM"}


# ---------------------------------------------------------------------------
# vocabulary
# ---------------------------------------------------------------------------

SUFFIXES = [("ies", "y"), ("ied", "y"), ("iest", "y"), ("ier", "y"), ("ily", "y"),
            ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("d", ""), ("es", ""),
            ("s", ""), ("ly", ""), ("er", ""), ("er", "e"), ("est", ""), ("ness", ""),
            ("ment", ""), ("ful", ""), ("less", ""), ("ity", ""), ("ous", "")]


class Vocab:
    def __init__(self):
        self.words = set()
        for path in map(Path, DICT_PATHS):
            if path.exists():
                self.words = set(path.read_text(encoding="utf-8", errors="ignore").lower().split())
                break
        self.allow = set()
        if ALLOWLIST.exists():
            for line in ALLOWLIST.read_text(encoding="utf-8").splitlines():
                line = line.split("#", 1)[0].strip()
                if line:
                    self.allow.add(line.lower())

    @property
    def available(self):
        return bool(self.words)

    def known(self, w):
        w = w.lower()
        if w in self.words or w in self.allow or w in FUNC:
            return True
        for suf, rep in SUFFIXES:
            if w.endswith(suf) and len(w) > len(suf) + 1:
                base = w[: -len(suf)] + rep
                if base in self.words or base in self.allow:
                    return True
                if len(base) > 2 and base[-1] == base[-2] and base[:-1] in self.words:
                    return True
        return False

    def part_ok(self, p, corpus):
        """A half of a split: a function word, or a real word this text uses on
        its own elsewhere (or a long one). Names and mantra syllables split into
        rare dictionary scraps ("She|chen", "pad|am") that fail this."""
        if len(p) < 2:
            return False  # single letters: camel_join covers "whomI"
        if p in FUNC:
            return True
        return len(p) >= 3 and self.known(p) and (corpus.get(p, 0) >= 1 or len(p) >= 5)

    def best_split(self, token, corpus):
        """(k, strong) for the best two-word split of an unknown token, or None."""
        lw = token.lower()
        if len(lw) < 5 or lw in self.allow or self.known(lw):
            return None
        best = None
        for k in range(2, len(lw) - 1):
            a, b = lw[:k], lw[k:]
            if not (self.part_ok(a, corpus) and self.part_ok(b, corpus)):
                continue
            strong = (a in FUNC and len(a) >= 2) or (b in FUNC and len(b) >= 2)
            score = (strong, min(len(a), len(b)))
            if best is None or score > best[0]:
                best = (score, k, strong)
        return None if best is None else (best[1], best[2])


# ---------------------------------------------------------------------------
# detection — one line at a time, offsets local to the line
# ---------------------------------------------------------------------------

TOKEN = re.compile(r"[^\W\d_]+")


def word_counts(texts):
    out = {}
    for t in texts:
        for w in TOKEN.findall(t):
            out[w.lower()] = out.get(w.lower(), 0) + 1
    return out


def dominant_dash_style(texts):
    closed = sum(len(re.findall(rf"\w{EM_DASH}\w", t)) for t in texts)
    spaced = sum(len(re.findall(rf"\w {EM_DASH} \w", t)) for t in texts)
    return "spaced" if spaced > closed else "closed"


def english_line(line, vocab):
    """True when most of the line's words are English — not a mantra or a
    transliterated name list, where word_join would only produce noise."""
    toks = [t for t in TOKEN.findall(line) if len(t) >= 2]
    return bool(toks) and sum(vocab.known(t) for t in toks) / len(toks) >= 0.6


def detect(line, vocab, dash_style, corpus):
    """Raw hits: [(category, confidence, (start, end, new text))], with offsets in the line."""
    hits = []
    n = len(line)
    # a one-letter word run into a capitalised one: "OĀryā", "IPray"
    for m in re.finditer(r"(?<![^\W\d_])[OIA](?=[^\W\d_])", line):
        nxt = line[m.end():m.end() + 2]
        if len(nxt) == 2 and nxt[0].isupper() and nxt[1].islower():
            hits.append(("camel_join", "high", (m.end(), m.end(), " ")))
    for i in range(1, n):
        a, b = line[i - 1], line[i]
        # lower→Upper inside a word: "whomI", "toBuddha", "ĀryāTārā"
        if a.isalpha() and b.isalpha() and a.islower() and b.isupper():
            hits.append(("camel_join", "high", (i, i, " ")))
        # , ; : ! ? straight into a letter: "wheels,fire"
        elif a in PUNCT_NEEDS_SPACE and b.isalpha():
            hits.append(("punct_no_space", "high", (i, i, " ")))
        # sentence period straight into a capitalised word: "degeneration.By"
        elif a == "." and b.isupper() and i >= 3 and line[i - 2].islower() and line[i - 3].isalpha():
            hits.append(("punct_no_space", "high", (i, i, " ")))
    for m in re.finditer(r"(?<=\S) {2,}(?=\S)", line):
        hits.append(("double_space", "high", (m.start() + 1, m.end(), "")))
    for m in re.finditer(r"(?<=\S) +(?=[,;:.!?](?:\s|$))", line):
        hits.append(("space_before_punct", "high", (m.start(), m.end(), "")))
    for m in re.finditer(r"^\s+|\s+$", line):
        if 0 < m.end() - m.start() < n:
            hits.append(("edge_space", "review", (m.start(), m.end(), "")))
    for i, ch in enumerate(line):
        if ch in ODD_SPACE:
            visible = ch not in ("\u200b", "\ufeff")
            hits.append(("odd_space", "review", (i, i + 1, " " if visible else "")))
    if dash_style == "closed":
        for m in re.finditer(rf"(?<=\w)( +){EM_DASH}(?=\w)|(?<=\w){EM_DASH}( +)(?=\w)|(?<=\w)( +){EM_DASH}$", line):
            g = next(k for k in (1, 2, 3) if m.group(k))
            hits.append(("dash_spacing", "review", (m.start(g), m.end(g), "")))
    if vocab.available and english_line(line, vocab):
        for m in TOKEN.finditer(line):
            tok = m.group()
            if any(c.isupper() for c in tok[1:]):
                continue  # camel_join owns these
            sp = vocab.best_split(tok, corpus)
            if sp:
                k, strong = sp
                before = line[:m.start()].rstrip()
                if not strong and tok[0].isupper() and before and before[-1] not in ".!?:;\"“‘—(":
                    continue  # capitalised mid-sentence with no function-word half: a proper name
                hits.append(("word_join", "high" if strong else "review",
                             (m.start() + k, m.start() + k, " ")))
    return hits


def group_hits(line, hits):
    """Merge hits that touch the same stretch of non-space text into one issue.

    Returns [(lo, hi, categories, confidence, proposed)] with offsets in the line;
    `line[lo:hi]` is the text shown and matched as `original`.
    """
    spans = []
    for cat, conf, edit in hits:
        lo, hi, _ = edit
        removes = hi > lo
        while lo > 0 and not line[lo - 1].isspace():
            lo -= 1
        while hi < len(line) and not line[hi].isspace():
            hi += 1
        if removes:  # include the words either side of the removed space
            while lo > 0 and line[lo - 1].isspace():
                lo -= 1
            while lo > 0 and not line[lo - 1].isspace():
                lo -= 1
            while hi < len(line) and not line[hi].isspace():
                hi += 1
        spans.append([lo, hi, {cat}, conf, {edit}])
    spans.sort(key=lambda s: (s[0], s[1]))
    merged = []
    for s in spans:
        if merged and s[0] < merged[-1][1]:
            m = merged[-1]
            m[1] = max(m[1], s[1])
            m[2] |= s[2]
            m[3] = "high" if (m[3] == "high" and s[3] == "high") else "review"
            m[4] |= s[4]
        else:
            merged.append(s)
    out = []
    for lo, hi, cats, conf, edits in merged:
        proposed = line[lo:hi]
        for start, end, new in sorted(edits, reverse=True):
            proposed = proposed[:start - lo] + new + proposed[end - lo:]
        out.append((lo, hi, sorted(cats), conf, proposed))
    return out


class Detector:
    """Finds issues in the lines and titles of one edition."""

    def __init__(self, lines):
        self.vocab = Vocab()
        self.dash_style = dominant_dash_style(lines)
        self.corpus = word_counts(lines)

    def issues(self, line) -> list[dict]:
        return [
            {"line_offset": lo, "original": line[lo:hi], "proposed": proposed, "categories": categories,
             "confidence": confidence, "line_before": line, "line_after": line[:lo] + proposed + line[hi:]}
            for lo, hi, categories, confidence, proposed in group_hits(
                line, detect(line, self.vocab, self.dash_style, self.corpus))
        ]


# ---------------------------------------------------------------------------
# the edition on the library
# ---------------------------------------------------------------------------

def live_titles(client, edition_id) -> dict[str, str]:
    """The titles of the text and of its table of contents, and where each one is."""
    edition = client.get(f"/v2/editions/{edition_id}")
    titles = dict.fromkeys(client.get(f"/v2/texts/{edition['text_id']}")["title"].values(), "text")

    def walk(sections):
        for section in sections:
            for title in section["title"].values():
                in_text = titles.get(title, "").startswith("text")
                titles[title] = "text, table of contents" if in_text else "table of contents"
            walk(section["subsections"])

    for toc in client.get(f"/v2/editions/{edition_id}/table-of-contents"):
        walk(toc["sections"])
    return titles


# ---------------------------------------------------------------------------
# mapping file
# ---------------------------------------------------------------------------

def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load_map(path):
    path = Path(path)
    if not path.exists():
        sys.exit(f"no mapping at {path}")
    return path, json.loads(path.read_text(encoding="utf-8"))


def save_map(path, m, action, **details):
    m["history"].append({"at": now(), "action": action, **details})
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    write_report(path, m)


def issue_key(i):
    """What an issue keeps from one scan to the next."""
    place = i["line_before"] if "where" in i else (i["segment"], i["line"])
    return place, i["original"], i["line_before"][:i["line_offset"]].count(i["original"])


def fix(line, issue):
    start = issue["line_offset"]
    return line[:start] + issue["proposed"] + line[start + len(issue["original"]):]


def propose(issue, proposed):
    """Replace what the detector proposed."""
    issue["proposed"] = issue["proposed_override"] = proposed
    issue["line_after"] = fix(issue["line_before"], issue)


def select(m, decision=None, status=None, titles=None):
    return [
        i for i in m["issues"]
        if decision in (None, i["decision"]) and status in (None, i["status"]) and titles in (None, "where" in i)
    ]


def write_report(json_path, m):
    def code(s):
        return "`" + s.replace("|", "\\|").replace("\u00a0", "⍽") + "`"

    def count(**which):
        return len(select(m, **which))

    lines = [
        f"# Spacing map — {m['note_stem']}",
        "",
        f"Edition `{m['edition_id']}` on {m['env']} · scanned {m['scanned_at']} · "
        f"{m['segments']} segments, {m['lines']} lines.",
        "",
        f"**{len(m['issues'])} issues** — approved {count(decision='approved')}, "
        f"rejected {count(decision='rejected')}, pending {count(decision='pending')} · fixed {count(status='fixed')}, "
        f"open {count(status='open')}, gone {count(status='gone')}",
        "",
        "The JSON beside this file is the source of truth; this table is regenerated from it.",
        "",
        "| ID | Where | Category | Conf. | Found | Proposed | Decision | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i in m["issues"]:
        cells = (i["id"], place(i), ", ".join(i["categories"]), i["confidence"], code(i["original"]),
                 code(i["proposed"]), i["decision"], f"{i['status']} {(i['fixed_at'] or '')[:19]}".strip())
        lines.append(f"| {' | '.join(cells)} |")
    lines += ["", "## In context", ""]
    for i in m["issues"]:
        lines.append(f"- **{i['id']}** {place(i)}: {code(i['line_before'])}  ")
        lines.append(f"  → {code(i['line_after'])}" + (f"  \n  _{i['comment']}_" if i["comment"] else ""))
    json_path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def place(issue):
    """Where the issue is, for people."""
    return f"title, {issue['where']}" if "where" in issue else f"^{issue['segment']} line {issue['line']}"


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

def cmd_scan(args):
    note = Path(args.note).resolve()
    if not note.is_file():
        sys.exit(f"no note at {note}")
    env = envs.get(args.env)
    library = text.Library(env, Client(env), "translation")
    edition_id = library.ids(note, library.ledger)[0].get("edition_id")
    if not edition_id:
        sys.exit(f"{note.name} has no edition on {env.name}")
    segments = library.client.segments(edition_id)
    lines = [line for segment in segments for line in segment["text_lines"]]
    detector = Detector(lines)
    if not detector.vocab.available:
        print("warning: no system word list found — word_join detection is off")

    found = [
        {"segment": segment["reference"], "segment_id": segment["id"], "line": n, **issue}
        for segment in segments for n, line in enumerate(segment["text_lines"]) for issue in detector.issues(line)
    ]
    titles = live_titles(library.client, edition_id)
    found += [{"where": where, **issue} for title, where in titles.items() for issue in detector.issues(title)]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{note.stem}.spacing-map.json"
    old = load_map(path)[1] if path.exists() else {"issues": [], "history": []}
    known = {issue_key(i): i for i in old["issues"]}
    next_id = 1 + max((int(i["id"][1:]) for i in old["issues"]), default=0)
    issues = []
    for issue in found:
        previous = known.get(issue_key(issue), {"status": "fixed"})
        if previous["status"] == "fixed":  # new, or the same error again
            issue = {"id": f"S{next_id:03d}", **issue, "decision": "pending", "comment": None}
            next_id += 1
        else:
            del known[issue_key(issue)]
            issue = {**previous, **issue}
            if previous.get("proposed_override") is not None:
                propose(issue, previous["proposed_override"])
        issues.append({**issue, "status": "open", "fixed_at": None})
    for issue in known.values():
        issues.append({**issue, "status": "gone"} if issue["status"] == "open" else issue)
    issues.sort(key=lambda i: int(i["id"][1:]))

    m = {
        "note": rel(note), "note_stem": note.stem, "env": env.name, "edition_id": edition_id, "scanned_at": now(),
        "segments": len(segments), "lines": len(lines), "issues": issues, "history": old["history"],
    }
    still_open = select(m, status="open")
    save_map(path, m, "scan", open=len(still_open))
    print(f"edition {edition_id} on {env.name}: {len(segments)} segments, {len(lines)} lines")
    print(f"open issues: {len(still_open)}  (high {sum(i['confidence'] == 'high' for i in still_open)}, "
          f"review {sum(i['confidence'] == 'review' for i in still_open)}), "
          f"{len(select(m, status='open', titles=True))} of them in titles")
    print(f"mapping: {path}\nreview : {path.with_suffix('.md')}")


def find_issues(m, names) -> list[dict]:
    """The issues with these ids, or the open ones of a group."""
    by_id, found = {i["id"]: i for i in m["issues"]}, []
    for name in ",".join(names or []).split(","):
        name = name.strip()
        if name in ("all", "high", "review"):
            found += [i for i in select(m, status="open") if name in ("all", i["confidence"])]
        elif name in by_id:
            found.append(by_id[name])
        elif name:
            sys.exit(f"unknown issue id: {name}")
    return found


def cmd_decide(args):
    path, m = load_map(args.map)
    for change in args.set or []:
        name, _, proposed = change.partition("=")
        for issue in find_issues(m, [name]):
            propose(issue, proposed)
    for issue in find_issues(m, args.approve):
        issue["decision"] = "approved"
    for issue in find_issues(m, args.reject):
        issue["decision"] = "rejected"
    for remark in args.comment or []:
        name, _, comment = remark.partition("=")
        for issue in find_issues(m, [name]):
            issue["comment"] = comment
    save_map(path, m, "decide", approve=args.approve, reject=args.reject, set=args.set)
    print(", ".join(f"{d} {len(select(m, decision=d))}" for d in ("approved", "rejected", "pending")))


def cmd_add(args):
    """Record an issue by hand — a user report, or a join the detector cannot
    split correctly (e.g. a lost letter: "godsowered" -> "gods cowered")."""
    path, m = load_map(args.map)
    segments = Client(envs.get(m["env"])).segments(m["edition_id"])
    segment = next((s for s in segments if s["reference"] == args.segment), None)
    if not segment or not 0 <= args.line < len(segment["text_lines"]):
        sys.exit(f"no line {args.line} in segment ^{args.segment}")
    line = segment["text_lines"][args.line]
    if line.count(args.original) != 1:
        sys.exit(f"{args.original!r} occurs {line.count(args.original)} times in {line!r}")
    issue = {
        "id": f"S{1 + max((int(i['id'][1:]) for i in m['issues']), default=0):03d}",
        "segment": args.segment,
        "segment_id": segment["id"],
        "line": args.line,
        "line_offset": line.index(args.original),
        "original": args.original,
        "categories": ["manual"],
        "confidence": "review",
        "line_before": line,
        "decision": "pending",
        "comment": args.comment,
        "status": "open",
        "fixed_at": None,
    }
    propose(issue, args.proposed)
    m["issues"].append(issue)
    save_map(path, m, "add", id=issue["id"])
    print(f"added {issue['id']}: {place(issue)} {args.original!r} -> {args.proposed!r}")


def fixed_segments(approved, segments) -> dict:
    """The new lines of each segment that has approved issues, by its id."""
    live, fixed = {segment["id"]: segment["text_lines"] for segment in segments}, {}
    for i in approved:
        if live.get(i["segment_id"], [])[i["line"]:i["line"] + 1] != [i["line_before"]]:
            sys.exit(f"{i['id']}: {place(i)} isn't what was scanned anymore. Run scan again.")
    for i in sorted(approved, key=lambda i: i["line_offset"], reverse=True):
        lines = fixed.setdefault(i["segment_id"], list(live[i["segment_id"]]))
        if not lines[i["line"]].startswith(i["original"], i["line_offset"]):
            sys.exit(f"{i['id']} overlaps with another approved issue of the same line. Reject one of them.")
        lines[i["line"]] = fix(lines[i["line"]], i)
    return fixed


def cmd_apply(args):
    path, m = load_map(args.map)
    env = envs.get(m["env"])
    client = Client(env)
    approved = select(m, decision="approved", status="open", titles=False)
    fixed = fixed_segments(approved, client.segments(m["edition_id"]))
    print(f"edition {m['edition_id']} on {env.name}: {len(approved)} approved issues in {len(fixed)} segments")
    for i in approved:
        print(f"  {i['id']:5} {place(i)}  {i['original']!r} -> {i['proposed']!r}")
    if not fixed or not args.yes:
        print("\nNothing sent." + (" Add --yes after the person agreed." if fixed else ""))
        return
    envs.check_confirmed(env, args.confirm)
    for segment_id, lines in fixed.items():
        client.call("PATCH", f"/v2/segments/{segment_id}", {"text_lines": lines})
        done = [i for i in approved if i["segment_id"] == segment_id]
        for i in done:
            i.update(status="fixed", fixed_at=now())
        save_map(path, m, "apply", fixed=[i["id"] for i in done])
    cmd_verify(args)


def cmd_verify(args):
    path, m = load_map(args.map)
    client = Client(envs.get(m["env"]))
    segments = client.segments(m["edition_id"])
    lines = {(s["id"], n): line for s in segments for n, line in enumerate(s["text_lines"])}
    titles = live_titles(client, m["edition_id"])
    for i in select(m, decision="approved", status="open", titles=True):
        if i["line_before"] not in titles:
            i.update(status="fixed", fixed_at=now())
    fixed = select(m, status="fixed", titles=False)
    missing = [i for i in fixed if i["proposed"] not in lines.get((i["segment_id"], i["line"]), "")]
    print(f"edition {m['edition_id']}: {len(segments)} segments (scanned {m['segments']}), "
          f"{len(lines)} lines (scanned {m['lines']})")
    print(f"fixes on the library: {len(fixed) - len(missing)} of {len(fixed)}")
    for i in missing:
        print(f"  MISSING {i['id']} {place(i)}: {lines.get((i['segment_id'], i['line']))!r}")
    for i in select(m, decision="approved", status="open", titles=True):
        print(f"  OPEN {i['id']} {place(i)}: fix it in the note, and update the library from there")
    detector = Detector(lines.values())
    print(f"hits that are still in the text: {sum(len(detector.issues(line)) for line in lines.values())} "
          f"(rejected in the mapping: {len(select(m, decision='rejected'))})")
    save_map(path, m, "verify", missing=[i["id"] for i in missing])


def note_lines(lines, issue) -> tuple[range | list, bool]:
    """The lines of a note that can have the issue, and whether they are the block of its segment.

    A title can be in the frontmatter and in headings. A copy of the text can be without block ids, such as a
    trilingual layout: then it can be any line.
    """
    if "where" in issue:
        body = lines.index("---", 1) if lines[0] == "---" else 0
        return [n for n, line in enumerate(lines) if n < body or line.startswith("#")], False
    block_id = re.compile(rf"\s\^{re.escape(str(issue['segment']))}\s*$")
    end = next((n for n, line in enumerate(lines) if block_id.search(line) and not line.startswith("#")), None)
    if end is None:
        return range(len(lines)), False
    start = end
    while start > 0 and lines[start - 1].strip() and not lines[start - 1].startswith("![["):
        start -= 1
    return range(start, end + 1), True


def fix_note(lines, approved) -> tuple[list, list]:
    """Fix the lines of a note. Returns the issues that are fixed now, and those that a person has to look at."""
    done, manual, groups = [], [], {}
    for i in sorted(approved, key=lambda i: i["fixed_at"] or "pending"):
        groups.setdefault((i.get("segment_id"), i.get("line"), i["line_before"]), []).append(i)
    for (*_, before), issues in groups.items():
        after = before
        for i in sorted(issues, key=lambda i: i["line_offset"], reverse=True):
            after = fix(after, i)
        numbers, is_block = note_lines(lines, issues[0])
        hits = [n for n in numbers if before in lines[n]]
        if len(hits) == 1 or hits and "where" in issues[0]:
            for n in hits:
                lines[n] = lines[n].replace(before, after)
            done += issues
        elif not any(after in lines[n] for n in numbers):
            # The line has another form in the note, such as with emphasis, so look for the words alone.
            for i in issues:
                hits = [n for n in numbers if lines[n].count(i["original"]) == 1] if is_block else []
                if len(hits) == 1:
                    lines[hits[0]] = lines[hits[0]].replace(i["original"], i["proposed"])
                    done.append(i)
                elif not is_block or not any(i["proposed"] in lines[n] for n in numbers):
                    manual.append(i)
    return done, manual


def cmd_note(args):
    path, m = load_map(args.map)
    target = Path(args.file).resolve() if args.file else VAULT / m["note"]
    old = target.read_text(encoding="utf-8").split("\n")
    new = list(old)
    done, manual = fix_note(new, [i for i in select(m, decision="approved") if i["status"] != "gone"])
    print("\n".join(difflib.unified_diff(old, new, target.name, target.name, lineterm="", n=0)) or "(no changes)")
    print(f"\n{len(done)} fixed, {len(manual)} need a hand")
    for i in manual:
        print(f"  {i['id']} {place(i)}: {i['original']!r} isn't there exactly once")
    if not args.write:
        print("\nNothing written." + (" Add --write after the person agreed." if done else ""))
    elif done:
        target.write_text("\n".join(new), encoding="utf-8")
        save_map(path, m, "note", file=rel(target), ids=[i["id"] for i in done])
        print(f"written: {target}")


def cmd_report(args):
    path, m = load_map(args.map)
    write_report(path, m)
    print(path.with_suffix(".md"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(run, argument="map"):
        name = run.__name__.removeprefix("cmd_")
        added = commands.add_parser(name)
        added.add_argument(argument)
        added.set_defaults(run=run)
        return added

    scan = command(cmd_scan, "note")
    scan.add_argument("--env", required=True, choices=sorted(envs.ENVIRONMENTS))
    decide = command(cmd_decide)
    decide.add_argument("--approve", nargs="*", help="ids, comma lists, 'all', 'high' or 'review'")
    decide.add_argument("--reject", nargs="*")
    decide.add_argument("--set", nargs="*", help="ID=replacement text for the whole `original` snippet")
    decide.add_argument("--comment", nargs="*", help="ID=free text")
    add = command(cmd_add)
    add.add_argument("--segment", required=True)
    add.add_argument("--line", type=int, required=True)
    add.add_argument("--original", required=True)
    add.add_argument("--proposed", required=True)
    add.add_argument("--comment")
    apply = command(cmd_apply)
    apply.add_argument("--yes", action="store_true", help="send the fixes")
    apply.add_argument("--confirm", metavar="ENV", help="the name of the protected environment to change")
    command(cmd_verify)
    note = command(cmd_note)
    note.add_argument("--file", help="another copy of the text in the vault")
    note.add_argument("--write", action="store_true")
    command(cmd_report)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    try:
        main()
    except ApiError as error:
        sys.exit(str(error))
