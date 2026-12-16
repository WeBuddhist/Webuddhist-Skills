"""List the short forms, signs and patterns of a root text that need a decision before it is translated: how should
each one be written in the target language? Works for any script. It only lists; the user decides.

usage: python -I -X utf8 -B list_marks.py <root text or chapter folder> [most per group, default 25]

Groups: a short word between two "…" (elision formulas such as …pe…), other ellipses, dashes, bracketed notes by their
brackets, short words with a full stop inside a sentence (syā., 2 to 4 letters), numbers at the start of a line,
markers such as [^d1], and every other sign that is not a letter, a digit or an everyday punctuation mark.
Each line: count, the form, one block ID and a piece of the text around it.
"""
import collections, pathlib, re, sys, unicodedata

if len(sys.argv) not in (2, 3):
    sys.exit(__doc__)
src, most = pathlib.Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 25
ID = re.compile(r"\^([0-9A-Za-z-]+)\s*$")
EVERYDAY = set(".,;:?!'\"()“”‘’-#*_>…—–[]{}。，、；：？！「」『』（）।॥၊။")
GROUPS = [  # name, pattern, shown form
    ("between two ellipses", re.compile(r"…\s?([^\s….,;:?!]{1,4})\s?(?=…)"), lambda m: f"…{m.group(1)}…"),
    ("ellipsis", re.compile(r"…+|\.{3,}"), lambda m: m.group()),
    ("dash", re.compile(r"[—–]+"), lambda m: m.group()),
    ("note marker", re.compile(r"\[\^([a-z]+)[^\]]*\]"), lambda m: f"[^{m.group(1)}…]"),
    ("bracketed note", re.compile(r"\[(?!\^)[^\]]*\]|\{[^}]*\}|〔[^〕]*〕|【[^】]*】"), lambda m: m.group()[0] + "…" + m.group()[-1]),
    ("short form with a full stop", re.compile(r"(?<![\w.])([^\W\d_][^\W_]{1,3}\.)(?=\s?(?:[^\W_A-ZĀ-ŽḀ-Ỿ]|\d|[^\w\s.…“\"]))"), lambda m: m.group(1)),
    ("number at the start of a line", re.compile(r"^#*\s*\d+([.):]?)"), lambda m: f"1{m.group(1)}"),
]
files = sorted(src.glob("*.md")) if src.is_dir() else [src]
found = {name: collections.OrderedDict() for name, *_ in GROUPS} | {"other sign": collections.OrderedDict()}
waiting = []


def note(group, form, line, pos):
    row = found[group].setdefault(form, [0, "", line[max(0, pos - 25):pos + 35].strip()])
    row[0] += 1
    if not row[1]:
        waiting.append(row)


for f in files:
    text = f.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    if text.startswith("---\n"):
        text = text[text.index("\n---", 3) + 4:]
    for line in text.splitlines():
        m = ID.search(line)
        body = (line[:m.start()] if m else line).replace("↩️", " ").rstrip()  # ↩️ = our own subtitle marker
        for name, rx, form in GROUPS:
            for x in rx.finditer(body):
                note(name, form(x), body, x.start())
        for k, c in enumerate(re.sub(r"\[\^[^\]]*\]", lambda x: " " * len(x.group()), body)):
            if not c.isspace() and c not in EVERYDAY and unicodedata.category(c)[0] in "PSC":
                note("other sign", f"{c} (U+{ord(c):04X})", body, k)
        if m:
            for row in waiting:
                row[1] = row[1] or "^" + m.group(1)
            waiting.clear()

for name, rows in found.items():
    if rows:
        print(f"\n{name}: {sum(r[0] for r in rows.values())} in {len(rows)} form(s)")
        for form, (n, i, around) in sorted(rows.items(), key=lambda x: -x[1][0])[:most]:
            print(f"{n:6d}  {form}   {i}   {around}")
