"""Bring the segments of an edition on the library up to the note, in place.

A segment that stays keeps its id, and with it its alignments, tags and cues, and everything outside the library that
points at it. `Changes` finds out what becomes of each segment:

  kept     its text, type or reference may change
  split    a part of a kept segment becomes a segment of its own
  merged   its text is in a kept segment now, which also takes over its alignments
  removed  its text is gone
  new      its text wasn't there before

Segments are dicts with `reference`, `type` and `text_lines`, as the library returns them.
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

# How much of either one two segments have to share. Less is a boundary that moved by a syllable or two.
MIN_SHARE = 0.2
PUNCTUATION = r"\s!-/:-?\[\]«»“”‘’—–·\u0f04-\u0f14\u0f3a-\u0f3d\u3001-\u3011\uff01-\uff0f\uff1a-\uff1f"
CHINESE = r"\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"
# A word, a Tibetan syllable, or a Chinese character, because Chinese has no spaces.
WORD = re.compile(f"[{CHINESE}]|[^{PUNCTUATION}{CHINESE}]+")


def text(segment) -> str:
    return "".join(segment["text_lines"])


def from_payload(edition) -> list[dict]:
    """The segments that the vault's parser built, with their text instead of positions."""
    return [
        {
            "reference": segment["reference"],
            "type": segment["type"],
            "text_lines": [edition["content"][line["start"]:line["end"]] for line in segment["lines"]],
        }
        for segment in edition["segmentation"]["segments"]
    ]


def references(segments) -> list:
    return [segment["reference"] for segment in segments]


def _cut(lines, offset):
    """The lines before and after a position in their text."""
    before, after = [], []
    for line in lines:
        before.append(line[:max(offset, 0)])
        after.append(line[max(offset, 0):])
        offset -= len(line)
    return list(filter(None, before)), list(filter(None, after))


def _phrases(segments) -> list[tuple]:
    """Each word with the two after it, the index of its segment, and its place there."""
    words = [
        (word[0], index, word.start())
        for index, segment in enumerate(segments) for word in WORD.finditer(text(segment))
    ]
    return [(tuple(word for word, *_ in words[n:n + 3]), *place) for n, (_, *place) in enumerate(words)]


def _match_phrases(old, new) -> dict[int, int]:
    """The phrases that are in both texts, in the same order: first those that come only once, then the ones next to
    them."""
    counts = [Counter(phrase for phrase, *_ in side) for side in (old, new)]
    unique = [[n for n, (phrase, *_) in enumerate(side) if all(c[phrase] == 1 for c in counts)] for side in (old, new)]
    matcher = SequenceMatcher(None, [old[n][0] for n in unique[0]], [new[n][0] for n in unique[1]], autojunk=False)
    matches = {
        unique[0][a + n]: unique[1][b + n] for a, b, size in matcher.get_matching_blocks() for n in range(size)
    }
    taken = set(matches.values())
    for step in (1, -1):
        for x, y in list(matches.items()):
            x, y = x + step, y + step
            while 0 <= x < len(old) and 0 <= y < len(new) and x not in matches and y not in taken \
                    and old[x][0] == new[y][0]:
                matches[x] = y
                taken.add(y)
                x, y = x + step, y + step
    return matches


class Changes:
    """What becomes of each segment of the library. Segments are named by their index in the two lists."""

    def __init__(self, live: list[dict], note: list[dict]):
        self.live, self.note = live, note
        self.kept: dict[int, int] = {}                # note -> live
        self.split: dict[int, tuple[int, int]] = {}   # note -> live, and where its text starts there
        self.merged: dict[int, int] = {}              # live -> note
        self._match_text()
        for key in (lambda s: (s["reference"], text(s)), text, lambda s: s["reference"], lambda s: None):
            self._match_between(key)
        self.new = [j for j in range(len(note)) if j not in self.kept and j not in self.split]
        stays = set(self.kept.values())
        self.gone = {
            segment["id"]: live[self.kept[self.merged[i]]]["id"] if i in self.merged else None
            for i, segment in enumerate(live) if i not in stays
        }

    def _match_text(self):
        """Match the segments that share text, wherever their boundaries are now."""
        old, new = _phrases(self.live), _phrases(self.note)
        shared, starts = Counter(), {}
        for x, y in sorted(_match_phrases(old, new).items()):
            (_, i, offset), (_, j, _) = old[x], new[y]
            shared[i, j] += 1
            starts.setdefault((i, j), offset)
        lengths = [Counter(index for _, index, _ in side) for side in (old, new)]
        sources = {}
        for i, j in sorted(shared):
            if shared[i, j] >= MIN_SHARE * min(lengths[0][i], lengths[1][j]):
                sources.setdefault(j, []).append(i)

        used = set()
        for j, found in sorted(sources.items()):
            if unused := [i for i in found if i not in used]:
                self.kept[j] = unused[0]
                used.add(unused[0])
            else:
                self.split[j] = found[-1], starts[found[-1], j]
        for j, found in sorted(sources.items()):
            for i in found:
                if i not in used:
                    self.merged.setdefault(i, j)

    def _match_between(self, key):
        """Match the segments between two matched ones that have the same key."""
        source = self.kept | {j: i for j, (i, _) in self.split.items()} | {len(self.note): len(self.live)}
        before = previous = -1
        for j, i in sorted(source.items()):
            notes = range(previous + 1, j)
            lives = [n for n in range(before + 1, i) if n not in self.merged] if notes else []
            keys = [key(self.live[n]) for n in lives], [key(self.note[n]) for n in notes]
            for a, b, size in SequenceMatcher(None, *keys, autojunk=False).get_matching_blocks():
                self.kept.update(zip(notes[b:b + size], lives[a:a + size]))
            previous, before = j, i

    def _changed(self, *names):
        return [j for j, i in sorted(self.kept.items()) if any(self.live[i][n] != self.note[j][n] for n in names)]

    def __bool__(self):
        return bool(self.new or self.split or self.gone or self._changed("reference", "type", "text_lines"))

    def __str__(self):
        counts = {
            "with another text": len(self._changed("text_lines")),
            "with another reference": len(self._changed("reference")),
            "with another type": len(self._changed("type")),
            "split off": len(self.split),
            "new": len(self.new),
            "merged": len(self.merged),
            "removed": len(self.gone) - len(self.merged),
        }
        return ", ".join(f"{number} {what}" for what, number in counts.items() if number)

    def details(self) -> list[str]:
        """A line for each segment that appears or disappears."""
        live, note = references(self.live), references(self.note)
        removed = [segment for segment in self.live if self.gone.get(segment["id"], "") is None]
        return [
            *(f"^{live[i]}: split, a part is ^{note[j]} now" for j, (i, _) in sorted(self.split.items())),
            *(f"^{live[i]}: merged into ^{note[j]}" for i, j in sorted(self.merged.items())),
            *(f"^{segment['reference']}: removed, {text(segment)[:60]!r}" for segment in removed),
            *(f"^{note[j]}: new, {text(self.note[j])[:60]!r}" for j in self.new),
        ]

    def send(self, client, edition_id, *, is_transliteration=False):
        """Make the segments of the edition the note's."""
        segmentation_id = client.segmentation_id(edition_id)
        path = f"/v2/segmentations/{segmentation_id}/segments"
        if self.gone:
            self._move_alignments(client, segmentation_id)
            if not is_transliteration:
                # A transliteration keeps its segment for a removed one. It lets go of the reference this way, so that
                # the next segment can have it.
                client.call("PATCH", path, [{"id": id, "reference": f"removed-{id}"} for id in self.gone])
            for segment in reversed(self.live):
                if segment["id"] in self.gone:
                    span = {"start": segment["lines"][0]["start"], "end": segment["lines"][-1]["end"]}
                    client.call("PATCH", f"/v2/editions/{edition_id}/content", {"type": "delete", **span})

        if changed := self._changed("reference", "type"):
            client.call("PATCH", path, [
                {"id": self.live[self.kept[j]]["id"], **{name: self.note[j][name] for name in ("reference", "type")}}
                for j in changed
            ])

        ids = {j: self.live[i]["id"] for j, i in self.kept.items()}
        lines = {j: self.live[i]["text_lines"] for j, i in self.kept.items()}
        keeper = {i: j for j, i in self.kept.items()}
        for j, (i, offset) in sorted(self.split.items(), reverse=True):
            lines[keeper[i]], lines[j] = _cut(lines[keeper[i]], offset)
            position = self.live[0]["lines"][0]["start"] + offset
            position += sum(len(text(segment)) for segment in self.live[:i] if segment["id"] not in self.gone)
            spans = []
            for line in lines[j]:
                spans.append({"start": position, "end": position + len(line)})
                position += len(line)
            part = {"reference": self.note[j]["reference"], "type": self.note[j]["type"], "lines": spans}
            ids[j] = client.call("POST", path, part)["id"]

        for j, segment in enumerate(self.note):
            if j not in ids:
                place = {"after_segment_id": ids[j - 1]} if j else {"before_segment_id": ids[min(ids)]}
                ids[j] = client.call("POST", path, {**segment, **place})["id"]
            elif lines[j] != segment["text_lines"]:
                client.call("PATCH", f"/v2/segments/{ids[j]}", {"text_lines": segment["text_lines"]})

    def _move_alignments(self, client, segmentation_id):
        """Give the alignments of a merged segment to the one that has its text now."""
        if not self.merged:
            return
        for aligned in client.get(f"/v2/segmentations/{segmentation_id}/alignments"):
            source, target = aligned["source_segmentation_id"], aligned["target_segmentation_id"]
            for pair in client.pages(f"/v2/segmentations/{source}/alignments/{target}"):
                ids = [pair[side]["id"] for side in ("source_segment", "target_segment")]
                moved = [self.gone.get(id, id) for id in ids]
                if moved != ids and all(moved):
                    client.call("PUT", f"/v2/segments/{moved[0]}/alignments/{moved[1]}")
