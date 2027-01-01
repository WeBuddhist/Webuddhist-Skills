"""A small stand-in for the parsers of a vault. It writes the same files, with the names that they use."""

import json
import re
import sys
from pathlib import Path

import yaml


def main(note, lint):
    note, lint = Path(note), Path(lint)
    _, head, body = note.read_text(encoding="utf-8").split("---\n", 2)
    fields = yaml.safe_load(head)
    text = json.loads(lint.read_text(encoding="utf-8"))["text_input"]
    content, segments, headings, yigchungs, pairs, links = "", [], [], [], [], []
    for block in re.split(r"\n{2,}", body.strip()):
        if heading := re.match(r"# (.*?)( \^[\w-]+)?$", block):
            headings.append((heading[1], len(content)))
            continue
        if link := re.fullmatch(r"!\[\[.*#\^([\w-]+)\]\]", block):
            links.append(link[1])
            continue
        lines, reference = re.fullmatch(r"(.*) \^([\w-]+)", block, re.S).groups()
        spans = []
        for line in lines.split("\n"):
            plain = re.sub("</?small>", "", line)
            span = {"start": len(content), "end": len(content) + len(plain)}
            if line != plain:
                yigchungs.append({"span": span})
            spans.append(span)
            content += plain
        segments.append({"lines": spans, "type": "verse", "reference": reference})
        pairs += [{"source_segment_reference": reference, "target_segment_reference": link} for link in links]
        links = []

    ends = [start for _, start in headings[1:]] + [len(content)]
    sections = [
        {"title": {fields["lang_tag"]: title}, "span": {"start": start, "end": end}}
        for (title, start), end in zip(headings, ends)
    ]
    metadata = {"type": "critical", "source": fields.get("source"), "script": "Latn", "colophon": ""}
    if fields["file_type"] == "transliteration":
        metadata.update(type="transliteration", phonetics_for=fields["phonetics_for"])
    folder = Path(__file__).parent / "output" / note.stem
    folder.mkdir(parents=True)
    for name, data in {
        "text": text,
        "edition": {"content": content, "metadata": metadata, "segmentation": {"segments": segments}},
        "toc": {"sections": sections},
        "yigchungs": {"yigchungs": yigchungs},
        "alignment": {"alignments": pairs},
    }.items():
        (folder / f"{note.stem}.{name}.json").write_text(json.dumps(data), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
