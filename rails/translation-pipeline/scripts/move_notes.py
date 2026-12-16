"""Move the notes of a finished translation out of its text: variant readings become durchens [^d1] …, the editor's
remarks and references become footnotes [^f1] …. For any root and target language.

1) python -I -X utf8 -B move_notes.py inline <root.md> <out.md>
   Only for a root text whose notes are already [^dN] / [^fN]: writes a copy with the notes inline in brackets and
   without ↩️, to be split and translated. (A root text with inline brackets needs no copy.)

2) python -I -X utf8 -B move_notes.py table <root.md> <translation.md> <table.tsv> [--brackets "[] {}"]
   Lists every bracketed note of the translation, next to the note of the root text in the same place (the same block,
   the same position in the order). Never overwrites a table. Then the table is filled in, one row per note:
     lemma      the words of the translation that the variant replaces, exactly as they stand, before the note
     editions   who reads it so, as the root text names them: "sī. | syā."; several readings: "sī. ; ka."
     other      the other reading, translated; several readings with " ; " in the order of "editions"; left out: "( )"
     same       yes = it reads the same in this language, no = it means something else
     footnote   text of the footnote, for a remark or a reference (alone, or together with a variant)
     else       only for a row with neither lemma nor footnote: "remove" or "leave" (stays in the text as it is)
     reason     why same is yes or no
   Where the translation's word order turns two notes of a block round, correct root_keys and editions by hand.
   Filling in is translation work and needs the user's approval before step 3.

3) python -I -X utf8 -B move_notes.py write <root.md> <translation.md> <table.tsv> <editions.tsv> <track.md> [--write]
   editions.tsv: name in the root text <TAB> name in this language, approved by the user.
   Without --write nothing is written; the checks and the kept notes are printed.
     <translation.md>  every note moved; a durchen keeps the number it has in the root text
     <track.md>        only what matters to a reader: variants with same = no, and footnotes (not those of a dropped
                       variant, nor those with same = yes), numbered 1, 2, 3 … in reading order. Without links to the
                       root text: run add_transclusions.py on it afterwards.
   Footnotes that the translation already has are kept in both and numbered together with the new ones.
   Do this before the subtitle markers; a file with ↩️ or with durchens is refused.

Definitions, at the end of the file: footnotes, a blank line, durchens "[^d1]: <lemma> ༼<edition> | <edition>༽ <other>".
"""
import csv, pathlib, re, sys

args, opts = [a for a in sys.argv[1:] if not a.startswith("--")], [a for a in sys.argv[1:] if a.startswith("--")]
BRACKETS = "[] {}"
if "--brackets" in sys.argv:
    BRACKETS = sys.argv[sys.argv.index("--brackets") + 1]; args.remove(BRACKETS)
if not args or len(args) != {"inline": 3, "table": 4, "write": 6}.get(args[0]):
    sys.exit(__doc__)

ID = re.compile(r"\^([0-9A-Za-z][\w-]*)\s*$")
MARK = re.compile(r"\[\^([df])(\w+)\]")
DEF = re.compile(r"(?m)^\[\^([df])(\d+)\]: (.*)$")
NOTE = re.compile("|".join(  # a bracket that is no marker [^d1] and no link [[…]]
    rf"(?<!{re.escape(b[0])}){re.escape(b[0])}(?![\^{re.escape(b[0])}])[^{re.escape(b)}\n]*{re.escape(b[1])}(?!{re.escape(b[1])})"
    for b in BRACKETS.split()))
PLACE = re.compile(rf"(?:\[\^[df]\d+\])+|{NOTE.pattern}")  # where the root text has a note, in either form
COLUMNS = ["block", "nr", "root_keys", "root_note", "note", "before",
           "lemma", "editions", "other", "same", "footnote", "else", "reason"]


def read(path):
    return pathlib.Path(path).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


def parts(text):
    """frontmatter (with its lines ---), text without definitions, the definitions"""
    m = re.match(r"---\n.*?\n---\n", text, re.S)
    fm = m.group() if m else ""
    defs = {k + n: v for k, n, v in DEF.findall(text)}
    return fm, re.sub(r"(?m)^\[\^[df]\d+\]: .*\n?", "", text[len(fm):]).strip("\n") + "\n", defs


def blocks(body):
    """block ID -> (start, end) in the text; links to another file belong to no block"""
    out, start = {}, None
    pos = 0
    for line in body.splitlines(keepends=True):
        if line.strip() and not line.startswith("![["):
            start = pos if start is None else start
            m = ID.search(line)
            if m:
                out[m.group(1)] = (start, pos + len(line.rstrip("\n"))); start = None
        pos += len(line)
    return out


def rows_of(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def show(key, defs):
    """a root definition as a bracketed note: «lemma ༼a | b༽ x» -> «a | b: x»"""
    d = defs.get(key, "?")
    got = re.findall(r"༼(.*?)༽ ?([^༼]*)", d)
    return "; ".join(f"{e}: {v.strip()}" for e, v in got) if key[0] == "d" and got else d


# ------------------------------------------------------------------------------------------------ inline
if args[0] == "inline":
    fm, body, defs = parts(read(args[1]))
    n = len(re.findall(r"(?:\[\^[df]\d+\])+", body))
    body = re.sub(r"(?:\[\^[df]\d+\])+", lambda m: " [" + "; ".join(show(k + i, defs) for k, i in MARK.findall(m.group())) + "]", body)
    out = pathlib.Path(args[2])
    if out.resolve() == pathlib.Path(args[1]).resolve():
        sys.exit("write the copy to another file")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(fm + "\n" + body.replace(" ↩️", "").replace("↩️", "").lstrip("\n"), encoding="utf-8", newline="\n")
    sys.exit(print(f"{out}: {n} notes inline"))

root_fm, root, root_defs = parts(read(args[1]))
fm, body, defs = parts(read(args[2]))
if any(k[0] == "d" for k in defs) or "↩️" in body:
    sys.exit(f"{args[2]} already has durchens or ↩️: merge it again from the chapter files first")
where, root_where = blocks(body), blocks(root)

# ------------------------------------------------------------------------------------------------ table
if args[0] == "table":
    if pathlib.Path(args[3]).exists():
        sys.exit(f"{args[3]} already exists, not touching it")
    rows, odd = [], []
    for b, (s, e) in where.items():
        mine = list(NOTE.finditer(body, s, e))
        theirs = list(PLACE.finditer(root, *root_where[b])) if b in root_where else []
        if len(mine) != len(theirs):
            odd.append(f"^{b}: {len(mine)} here, {len(theirs)} in the root text")
        for i, m in enumerate(mine):
            t = theirs[i].group() if len(mine) == len(theirs) else ""
            keys = [k + n for k, n in MARK.findall(t)]
            eds = [x for k in keys if k[0] == "d" for x in re.findall(r"༼(.*?)༽", root_defs.get(k, ""))]
            rows.append({"block": b, "nr": i + 1, "root_keys": " ".join(keys),
                         "root_note": " || ".join(f"{k}: {root_defs.get(k, '?')}" for k in keys) or t, "note": m.group(),
                         "before": body[max(s, m.start() - 90):m.start()].split("\n")[-1], "editions": " ; ".join(eds)})
    out = pathlib.Path(args[3]); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(["\t".join(COLUMNS)] + ["\t".join(str(r.get(c, "")).replace("\t", " ") for c in COLUMNS) for r in rows])
                   + "\n", encoding="utf-8", newline="\n")
    used = {k for r in rows for k in r["root_keys"].split()}
    print(f"{len(rows)} notes -> {out}")
    print(f"notes of the root text without a partner here: {sorted(set(root_defs) - used)[:20]}")
    print(f"blocks with another number of notes than the root text: {len(odd)}", *odd[:20], sep="\n  ")
    sys.exit()

# ------------------------------------------------------------------------------------------------ write
rows = rows_of(args[3])
names = dict(l.split("\t")[:2] for l in read(args[4]).splitlines() if "\t" in l)
notes = [(b, m) for b, (s, e) in where.items() for m in NOTE.finditer(body, s, e)]
errs = []
if [(b, m.group()) for b, m in notes] != [(r["block"], r["note"]) for r in rows]:
    sys.exit(f"the table ({len(rows)} rows) does not fit the notes of the translation ({len(notes)}): make it again")

GAP = r"(?:\[\^f\w+\])*"  # a footnote marker may stand anywhere in the lemma
taken = {int(k[1:]) for r in rows for k in r["root_keys"].split() if k[0] == "d"}
free = iter(x for x in range(max(taken, default=0) + 1, 10 ** 6))
plan = []  # (position of the marker, start and end of the bracket, row, durchen number, footnote?)
for (b, m), r in zip(notes, rows):
    r = {k: (v or "").strip() for k, v in r.items()}
    at = f"^{b} note {r['nr']}"
    start = m.start() - len(body[:m.start()]) + len(body[:m.start()].rstrip(" "))
    pos, num = start, None
    if r["lemma"]:
        keys = [k for k in r["root_keys"].split() if k[0] == "d"]
        num = int(keys[0][1:]) if keys else next(free)
        hits = list(re.compile(GAP.join(map(re.escape, r["lemma"]))).finditer(
            body, max(where[b][0], body.rfind("\n", 0, m.start()) + 1), start))
        if not hits:
            errs.append(f"{at}: the lemma is not in the line before the note: {r['lemma']}")
        else:
            pos = hits[-1].end()
        r["eds"] = [[x.strip() for x in g.split("|")] for g in r["editions"].split(" ; ")]
        r["others"] = [x.strip() for x in r["other"].split(" ; ")]
        errs += [f"{at}: no name for the edition «{x}»" for g in r["eds"] for x in g if x not in names]
        if len(r["eds"]) != len(r["others"]) or "" in r["others"]:
            errs.append(f"{at}: {len(r['eds'])} editions, {len([x for x in r['others'] if x])} readings")
        if r["same"] not in ("yes", "no"):
            errs.append(f"{at}: same must be yes or no")
        elif r["same"] == "no" and set(r["others"]) == {r["lemma"]}:
            errs.append(f"{at}: same = no, but every reading is the lemma itself")
    elif not r["footnote"] and r["else"] not in ("remove", "leave"):
        errs.append(f"{at}: no lemma, no footnote, and else is not remove or leave")
    if body[where[b][0]] == "#" and (r["lemma"] or r["footnote"]):
        errs.append(f"{at}: a heading takes no note: remove or leave it")
    plan.append((pos, start, m.end(), r, num))
if errs:
    sys.exit("\n".join(errs[:40]) + f"\n{len(errs)} problems, nothing written")


def build(copy):
    """the text with markers and its definitions; copy = the track copy"""
    edits = []
    for i, (pos, start, end, r, num) in enumerate(plan):
        if not r["lemma"] and not r["footnote"] and r["else"] == "leave":
            continue
        d = bool(r["lemma"]) and not (copy and r["same"] == "yes")
        f = bool(r["footnote"]) and not (copy and r["same"] == "yes")
        edits += [(start, end, i, ""), (pos, pos, i, (f"[^d{num}]" if d else "") + (f"[^fN{i}]" if f else ""))]
    out, at = [], 0
    for s, e, _, new in sorted(edits, key=lambda x: (x[0], x[2], x[1])):
        out += [body[at:s], new]; at = max(at, e)
    text = "".join(out) + body[at:]
    text = re.sub(r"((?:\[\^f\w+\])+)(\[\^d\d+\])", r"\2\1", text)  # the durchen first: its span ends at the marker
    f_new = {o: n for n, o in enumerate((x for k, x in MARK.findall(text) if k == "f"), 1)}
    d_old = [x for k, x in MARK.findall(text) if k == "d"]
    d_new = {o: n if copy else int(o) for n, o in enumerate(d_old, 1)}
    text = MARK.sub(lambda m: f"[^{m[1]}{(d_new if m[1] == 'd' else f_new)[m[2]]}]", text)
    by_num = {str(num): r for *_, r, num in plan if num}
    f_lines = [f"[^f{n}]: " + (plan[int(o[1:])][3]["footnote"] if o[0] == "N" else defs["f" + o]) for o, n in f_new.items()]
    d_lines = []
    for o, n in sorted(d_new.items(), key=lambda x: x[1]):
        r = by_num[o]
        d_lines.append(f"[^d{n}]: {r['lemma']} " + " ".join(
            f"༼{' | '.join(names[x] for x in g)}༽ {v}" for g, v in zip(r["eds"], r["others"]) if not (copy and v == r["lemma"])))
    return text, f_lines, d_lines


def whole(text, f_lines, d_lines, front):
    return front + "\n" + text.strip("\n") + "\n" + "".join("\n" + "\n".join(x) + "\n" for x in (f_lines, d_lines) if x)


leave = {i for i, (*_, r, _n) in enumerate(plan) if not r["lemma"] and not r["footnote"] and r["else"] == "leave"}
cut = [(s, e) for i, (_, s, e, _r, _n) in enumerate(plan) if i not in leave]
bare, at = [], 0
for s, e in cut:
    bare.append(body[at:s]); at = e
bare = MARK.sub("", "".join(bare) + body[at:])
ok = True
results = {}
for name, copy in (("translation", False), ("track copy", True)):
    text, f_lines, d_lines = results[copy] = build(copy)
    same_text = MARK.sub("", text) == bare
    left = len(NOTE.findall(text))
    once = all(sorted(x for k, x in MARK.findall(text) if k == kind) == sorted(re.match(r"\[\^.(\d+)", l)[1] for l in lines)
               for kind, lines in (("d", d_lines), ("f", f_lines)))
    good = same_text and once and left == len(leave)
    ok &= good
    print(f"{name}: durchens {len(d_lines)}, footnotes {len(f_lines)}, brackets left {left} (to leave: {len(leave)}); "
          f"text otherwise unchanged: {same_text}; every marker has one definition: {once} -> {'OK' if good else 'PROBLEM'}")
print("\nkept in the track copy:", *results[True][1], *results[True][2], sep="\n  ")
if not ok:
    sys.exit("\nnothing written")
if "--write" in opts:
    track = pathlib.Path(args[5])
    if track.exists():
        sys.exit(f"\n{track} exists: ask before replacing it, and move it away first")
    track.parent.mkdir(parents=True, exist_ok=True)
    track.write_text(whole(*results[True], fm), encoding="utf-8", newline="\n")
    pathlib.Path(args[2]).write_text(whole(*results[False], fm), encoding="utf-8", newline="\n")
    print(f"\nwritten: {args[2]}, {track}")
else:
    print("\ndry run, nothing written")
