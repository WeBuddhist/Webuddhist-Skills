"""Check translated chapters against the chapters of the root text, line by line. For any root and target language.

usage: python -I -X utf8 -B check_translation.py <root file or folder> <translation file or folder> [--mark ROOT=TARGET …]
  --mark ROOT=TARGET  how a short form or sign of the root is written in this language, as the user decided; once per
                      form. Examples: --mark "…pe…=…पे०…"   --mark "…pe…=…"   --mark "syā.=Thai ed.:"
                      Nothing after the "=" means that it is left out on purpose.
  --notes-moved  the notes are out of the text already: don't compare brackets
Folders: every .md in the translation folder is checked against the file of the same name.

Checks: the same block IDs in the same order; the same number of lines per block; per line the same number of
each --mark form, of other "…", of dashes (— and –) and of "[" / "{" notes, and the same heading level; one blank
line between blocks; Unicode NFC. A row of "……" or "——" counts as one. Exit 1 if anything differs.
"""
import argparse, pathlib, re, sys, unicodedata

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("root", type=pathlib.Path)
ap.add_argument("translation", type=pathlib.Path)
ap.add_argument("--mark", action="append", default=[], metavar="ROOT=TARGET")
ap.add_argument("--notes-moved", action="store_true")
a = ap.parse_args()

ID = re.compile(r"\^([0-9A-Za-z-]+)\s*$")
MARKS = []  # (pattern in the root, form in the translation), longest root form first
for m in sorted(a.mark, key=len, reverse=True):
    if "=" not in m or not m.split("=", 1)[0]:
        ap.error(f"--mark needs ROOT=TARGET: {m}")
    form, target = m.split("=", 1)
    MARKS.append((re.compile(r"\s?".join(map(re.escape, re.findall(r"…+|[^…]+", form))), re.I), target))
TARGETS = sorted({t for _, t in MARKS if t.strip("…")}, key=len, reverse=True)


def load(path):
    raw = path.read_bytes().decode("utf-8-sig")
    text = raw.replace("\r\n", "\n")
    if text.startswith("---\n"):
        text = text[text.index("\n---", 3) + 4:]
    return text.strip("\n"), [l for l in text.splitlines() if l.strip()]


def blocks(lines):
    out, n = [], 0
    for l in lines:
        n += 1
        m = ID.search(l)
        if m:
            out.append((m.group(1), n)); n = 0
    return out, n


def marks(line, is_root):
    """how often each form stands in the line: the --mark forms as the translation writes them, …, dashes, notes"""
    n = dict.fromkeys(TARGETS, 0)
    ellipses = 0
    if is_root:
        for rx, target in MARKS:
            line, k = rx.subn(" ", line)
            if target in n:
                n[target] += k
            elif target:  # written as a plain "…"
                ellipses += k
    else:
        for target in TARGETS:
            n[target] = line.count(target)
            line = line.replace(target, " ")
    n["…"] = ellipses + len(re.findall("…+", line))
    n["dashes"] = len(re.findall("[—–]+", line))
    n["notes"] = len(re.findall(r"\[(?!\^)|\{", line))  # not the markers [^f1]
    return n


if a.translation.is_dir():
    pairs = [(a.root / p.name, p) for p in sorted(a.translation.glob("*.md"))]
    for p in sorted(a.root.glob("*.md")):
        if not (a.translation / p.name).exists():
            print(f"{p.name}: not translated yet")
else:
    pairs = [(a.root, a.translation)]

failed = 0
for pf, tf in pairs:
    if not pf.exists():
        print(f"{tf.name}: PROBLEM, no root file of this name"); failed += 1; continue
    (_, P), (text, T) = load(pf), load(tf)
    (bp, _), (bt, tail) = blocks(P), blocks(T)
    errs = []
    ip, it = [i for i, _ in bp], [i for i, _ in bt]
    if ip != it:
        missing, extra = [i for i in ip if i not in set(it)], [i for i in it if i not in set(ip)]
        errs.append(f"block IDs differ: {len(ip)} in the root, {len(it)} here; missing {missing[:5]}, extra {extra[:5]}"
                    + ("" if missing or extra else "; same IDs in another order or repeated"))
    else:
        errs += [f"^{i}: {x} lines in the root, {y} here" for (i, x), (_, y) in zip(bp, bt) if x != y]
    if tail:
        errs.append(f"{tail} lines after the last block ID")
    if "\n\n\n" in text:
        errs.append("double blank line")
    if text != unicodedata.normalize("NFC", text):
        errs.append("not Unicode NFC")
    if not errs:  # the lines pair up, so compare them one by one
        block = iter(i for i, n in bp for _ in range(n))
        for x, y in zip(P, T):
            i = next(block)
            here = marks(y, False)
            for name, u in marks(x, True).items():
                if u != here[name] and not (name == "notes" and a.notes_moved):
                    errs.append(f"^{i}: {name}: {u} in the root, {here[name]} here")
            if re.match(r"#*", x).group() != re.match(r"#*", y).group():
                errs.append(f"^{i}: heading level")
    print(f"{tf.name}: " + (f"PROBLEMS {len(errs)}" if errs else f"OK, {len(bt)} blocks, {len(T)} lines"))
    for e in errs[:20]:
        print("   ", e)
    failed += bool(errs)
sys.exit(1 if failed else 0)
