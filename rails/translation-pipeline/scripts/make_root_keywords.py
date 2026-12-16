"""Keep only the root-language words of the English keyword map, as the keyword list for every other language of the
same audience profile. (The keyword extractor reads English only, so a text's keywords are found through English.)

usage: python -I -X utf8 -B make_root_keywords.py <text> <root> <audience>
  <text>  file name of the root text without .md     pi-4
  <root>  root language, the name of its folder      pali
  e.g. make_root_keywords.py pi-4 pali plain   or   make_root_keywords.py zh-1 chinese plain
in:  AI_translation/english/<text>-keywords-by-reference-<root>-english-<audience>.md   ([id] root=english, …)
out: AI_translation/<root>/<text>-keywords-by-reference-<root>-<audience>.md            ([id] root, …)
Pairs without a root word, "(no direct equivalent)=english", and repeats inside a block are dropped; a block left
with no keyword gets no line. Refuses to overwrite an existing output file.
"""
import pathlib, sys

if len(sys.argv) != 4:
    sys.exit(__doc__)
text, root, aud = sys.argv[1:]
B = pathlib.Path(__file__).resolve().parents[4]  # vault root
src = B / f"AI_translation/english/{text}-keywords-by-reference-{root}-english-{aud}.md"
out = B / f"AI_translation/{root}/{text}-keywords-by-reference-{root}-{aud}.md"
if not src.exists():
    sys.exit(f"not found: {src.relative_to(B).as_posix()}")
if out.exists():
    sys.exit(f"{out.name} already exists, not touching it")
rows = []
for line in src.read_text(encoding="utf-8-sig").splitlines():
    if not line.strip():
        continue
    i, body = line.split("] ", 1)
    words = dict.fromkeys(p.split("=", 1)[0] for p in body.split(", "))  # unique, in order
    words.pop("(no direct equivalent)", None)
    if words:
        rows.append(f"{i}] " + ", ".join(words))
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
print(out.name, len(rows), "lines")
