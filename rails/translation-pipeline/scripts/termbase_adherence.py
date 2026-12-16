"""Termbase adherence: for each block's root-language keywords, check that a locked term stands in that block of the
translation. Works for any root language and any target language, with nothing to set up.

usage: python -I -X utf8 -B termbase_adherence.py <root keywords.md> <termbase.md> <chapter folder> [report.md]
  e.g. … termbase_adherence.py AI_translation/pali/pi-4-keywords-by-reference-pali-plain.md <termbase> <chapters>

A keyword passes if ANY term of its senses is found (which sense fits depends on the context). A term is found if
  - it stands in the block as it is, ignoring case, spaces and punctuation; or
  - each of its words longer than 3 letters (all, if none is) has a word in the block that begins with the same letters,
    at least 60% of them: this lets endings differ. Where the words of the translation are very short (under 3.6 letters
    on average, as in Vietnamese), every word must be there whole instead.
It is a guide for reading, not proof: a reworded or strongly inflected term is reported, a look-alike word is not.
"""
import collections, pathlib, re, sys, unicodedata

if len(sys.argv) not in (4, 5):
    sys.exit(__doc__)
kw_path, tb_path, chapters = sys.argv[1:4]
report = sys.argv[4] if len(sys.argv) > 4 else None
ID = re.compile(r"\^([0-9A-Za-z-]+)\s*$")


def letters(s):
    s = unicodedata.normalize("NFC", s).lower()
    return "".join(c if unicodedata.category(c)[0] in "LM" else " " for c in s)


def bare(s):
    return re.sub(r"\s+", "", letters(s))


def prepare(text):
    text = re.sub(r"\s*\[[^\]]*\]", " ", text)  # without bracketed notes
    return letters(text).split(), bare(text)


def same_start(x, w):
    n = 0
    for a, b in zip(x, w):
        if a != b:
            break
        n += 1
    return n >= max(2, -(-len(x) * 6 // 10))


def found(term, block):
    words, text = block
    if bare(term) in text:
        return True
    parts = letters(term).split()
    if SHORT_WORDS:
        return all(x in words for x in parts)
    parts = [x for x in parts if len(x) > 3] or parts
    return all(any(same_start(x, w) for w in words) for x in parts)


blocks = {}
for p in pathlib.Path(chapters).glob("*.md"):
    buf = []
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        buf.append(line)
        m = ID.search(line)
        if m:
            blocks[m.group(1)] = prepare(" ".join(buf)); buf = []
lengths = [len(w) for words, _ in blocks.values() for w in words]
SHORT_WORDS = sum(lengths) / max(len(lengths), 1) < 3.6
blocks = {i: (set(words), text) for i, (words, text) in blocks.items()}

termbase = {}
for line in pathlib.Path(tb_path).read_text(encoding="utf-8-sig").splitlines():
    if ": {" in line:
        w, body = line.split(": {", 1)
        termbase[w] = [s.rsplit(": ", 1)[1] for s in body[:-1].split("; ")]
any_case = {k.lower(): v for k, v in termbase.items()}

total = miss = 0
misses, examples = collections.Counter(), collections.defaultdict(list)
for line in pathlib.Path(kw_path).read_text(encoding="utf-8-sig").splitlines():
    if not line.strip():
        continue
    i, body = line.split("] ", 1); i = i[1:]
    if i not in blocks:
        continue  # chapter not in the folder
    for k in body.split(", "):
        for word in k.split(" / "):
            terms = termbase.get(word) or any_case.get(word.lower())
            if not terms:
                continue
            total += 1
            if not any(found(t, blocks[i]) for t in terms):
                miss += 1; misses[(word, " | ".join(terms))] += 1
                if len(examples[word]) < 3:
                    examples[word].append(i)

print(f"checked {total} keyword occurrences in {len(blocks)} blocks; {miss} without the termbase term "
      f"({100 * miss / max(total, 1):.1f}%)")
out = [f"{n:4d}  {k}  ->  {t}   e.g. {', '.join(examples[k])}" for (k, t), n in misses.most_common()]
print("\n".join(out[:40]))
if report:
    pathlib.Path(report).write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
if not total:
    sys.exit("nothing was checked: wrong keyword file, termbase or chapter folder")
