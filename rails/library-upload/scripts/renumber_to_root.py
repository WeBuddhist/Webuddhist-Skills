#!/usr/bin/env python3
"""Give the segments of a translation or commentary the references of the root segments they are aligned with.

    renumber_to_root.py <notes or folders> --env <env> [--yes] [--confirm prod]

It changes the references of the segments on the library, and the ^block ids in the notes. They come from the alignment
on the library, which has to pair every segment with exactly one of the root. The notes don't have to follow the format
of the shared linter. Without --yes, nothing changes.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webuddhist import envs, frontmatter, text  # noqa: E402
from webuddhist.api import ApiError, Client  # noqa: E402
from webuddhist.segments import references  # noqa: E402

BLOCK_ID = re.compile(r"(?<=\s\^)[\w-]+(?=\s*$)")


class Skip(Exception):
    """Why a note can't be renumbered."""


def find_references(path, library) -> tuple[str, list[dict], list[str]]:
    """The edition of the note, its segments, and the reference that each of them should have."""
    try:
        root = text.root_path(frontmatter.read(path))
    except (ValueError, yaml.YAMLError) as error:
        raise Skip(error) from None
    if not root or not root.is_file():
        raise Skip("it doesn't name the note of its root text")
    edition_id, root_id = (library.ids(note, library.ledger)[0].get("edition_id") for note in (path, root))
    client = library.client
    if not edition_id or not root_id or not client.find(f"/v2/editions/{edition_id}"):
        raise Skip(f"it or its root text isn't on {library.env.name}")
    alignment = text.find_alignment(client, edition_id, root_id)
    if not alignment or alignment["target_edition_id"] != root_id:
        raise Skip("it isn't aligned with its root text")
    pairs = {
        (pair["source_segment"]["id"], pair["target_segment"]["reference"])
        for pair in client.pages(text.alignment_path(alignment))
    }
    segments, new = client.segments(edition_id), dict(pairs)
    if not len(pairs) == len(new) == len(set(new.values())) == len(segments):
        raise Skip("the alignment doesn't pair every segment with one of its own")
    return edition_id, segments, [new[segment["id"]] for segment in segments]


def renumber_note(path, old: list[str], new: list[str], yes: bool) -> int:
    """Change the block ids in the note, except those of headings. Returns how many are others."""
    lines = path.read_text(encoding="utf-8").split("\n")
    blocks = [
        number for number, line in enumerate(lines) if BLOCK_ID.search(line) and not line.lstrip().startswith("#")
    ]
    ids = [BLOCK_ID.search(lines[number])[0] for number in blocks]
    if ids not in (old, new):
        raise Skip("its block ids aren't the references on the library")
    if yes:
        for number, reference in zip(blocks, new):
            lines[number] = BLOCK_ID.sub(reference, lines[number])
        path.write_text("\n".join(lines), encoding="utf-8")
    return sum(was != reference for was, reference in zip(ids, new))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--env", required=True, choices=sorted(envs.ENVIRONMENTS))
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--confirm", metavar="ENV")
    args = parser.parse_args(argv)
    env = envs.get(args.env)
    if args.yes:
        envs.check_confirmed(env, args.confirm)
    library = text.Library(env, Client(env), "translation")
    for path in text.collect("translation", args.paths):
        try:
            edition_id, segments, new = find_references(path, library)
            changed = [{"id": s["id"], "reference": r} for s, r in zip(segments, new) if s["reference"] != r]
            in_note = renumber_note(path, references(segments), new, args.yes)
            if changed and args.yes:
                segmentation_id = library.client.segmentation_id(edition_id)
                library.client.call("PATCH", f"/v2/segmentations/{segmentation_id}/segments", changed)
            result = f"{len(changed)} segments on the library, and {in_note} block ids in the note"
        except Skip as reason:
            result = f"skipped: {reason}"
        print(f"{path.stem}: {result}")
    if not args.yes:
        print("Nothing changed. Add --yes to change them.")


if __name__ == "__main__":
    try:
        main()
    except ApiError as error:
        sys.exit(str(error))
