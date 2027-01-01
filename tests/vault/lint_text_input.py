"""A small stand-in for the linters of a vault. It writes the same files, and fills in the frontmatter like they do."""

import json
import re
import sys
from pathlib import Path

import yaml


def main(note):
    note = Path(note)
    source = note.read_text(encoding="utf-8")
    fields = yaml.safe_load(source.split("---\n")[1])
    output = Path(__file__).parent / "output"
    output.mkdir(exist_ok=True)
    for old in output.glob(f"{note.stem}.lint*"):
        old.unlink()
    if "license" not in fields:
        errors = {"errors": ["license: required field missing"]}
        (output / f"{note.stem}.lint.errors.json").write_text(json.dumps(errors), encoding="utf-8")
        return 1

    language = fields["lang_tag"]
    text = {
        "title": {language: fields["title"]},
        "language": language,
        "category_id": fields.get("category_id"),
        "license": fields["license"],
        "contributions": [],
    }
    if person := re.search(r"\[bdrc:(\w+)\]", fields.get("author", "")):
        text["contributions"].append({"type": "person", "role": "author", "bdrc_id": person[1], "ai_id": None})
    if tags := fields.get("tags"):
        text["tag_ids"] = tags
    (output / f"{note.stem}.lint.json").write_text(
        json.dumps({"source": str(note), "text_input": text}), encoding="utf-8"
    )
    if "linted" not in fields:
        note.write_text(source.replace("\n---\n", "\nlinted: true\n---\n", 1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
