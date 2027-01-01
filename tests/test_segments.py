import random
import unittest

from support import FakeLibrary

from webuddhist import envs
from webuddhist.api import ApiError
from webuddhist.segments import Changes, text

ONE = "May all beings have happiness and its causes."
TWO = "May they be free of suffering and its causes."
THREE = "May they never be parted from sorrowless bliss."
FOUR = "May they dwell in equanimity, without near and far."


def segment(reference, *lines, type="verse"):
    return {"reference": reference, "type": type, "text_lines": list(lines)}


class Edition:
    """An edition on the library, which is aligned with its root segment by segment."""

    def __init__(self, segments):
        self.client = FakeLibrary(envs.get("away"))
        text_id = self.client.create_text({"title": {"en": "Joy"}, "language": "en"})["id"]
        self.id, self.root_id = (self._create(text_id, segments) for _ in range(2))
        pairs = [
            {"source_segment_reference": s["reference"], "target_segment_reference": s["reference"]} for s in segments
        ]
        self.client.set_pairs(self.id, self.root_id, {"alignments": pairs})
        self.ids = {s["reference"]: s["id"] for s in self.segments}

    def _create(self, text_id, segments):
        content, listed = "", []
        for part in segments:
            lines = []
            for line in part["text_lines"]:
                lines.append({"start": len(content), "end": len(content) + len(line)})
                content += line
            listed.append({"reference": part["reference"], "type": part["type"], "lines": lines})
        body = {"content": content, "metadata": {"type": "critical"}, "segmentation": {"segments": listed}}
        return self.client.create_edition(text_id, body)["id"]

    @property
    def segments(self):
        return self.client.segments(self.id)

    @property
    def roots(self):
        """The root segments that each segment is aligned with, by their references."""
        found = {}
        for pair in self.client.pages(f"/v2/segmentations/s_{self.id}/alignments/s_{self.root_id}"):
            found.setdefault(pair["source_segment"]["reference"], set()).add(pair["target_segment"]["reference"])
        return found

    def change(self, note):
        changes = Changes(self.segments, note)
        changes.send(self.client, self.id)
        return changes


class ChangesTest(unittest.TestCase):
    def setUp(self):
        self.edition = Edition([segment("1", ONE), segment("2", TWO), segment("3", THREE), segment("4", FOUR)])
        self.ids = self.edition.ids

    def check(self, note, ids=None):
        """Send the note. Returns what became of the segments."""
        changes = self.edition.change(note)
        live = self.edition.segments
        self.assertEqual([{name: s[name] for name in note[0]} for s in live], note)
        self.assertFalse(Changes(live, note))
        for reference, id in (ids or {}).items():
            self.assertEqual(next(s["id"] for s in live if s["reference"] == reference), id, reference)
        return changes

    def test_nothing_changes(self):
        changes = self.check([segment("1", ONE), segment("2", TWO), segment("3", THREE), segment("4", FOUR)], self.ids)
        self.assertFalse(changes)
        self.assertEqual(self.edition.client.changes, [])

    def test_another_text_keeps_the_ids(self):
        note = [
            segment("1", "May ", "all living beings have happiness."),
            segment("2", TWO),
            segment("3", "Bliss"),
            segment("4", FOUR),
        ]
        changes = self.check(note, self.ids)
        self.assertEqual(str(changes), "2 with another text")
        self.assertEqual(self.edition.roots, {n: {n} for n in "1234"})
        self.assertEqual(len(self.edition.client.changes), 2)

    def test_another_reference_or_type_keeps_the_ids(self):
        note = [segment("2", ONE), segment("1", TWO, type="paragraph"), segment("3a", THREE), segment("4", FOUR)]
        changes = self.check(note, {"2": self.ids["1"], "1": self.ids["2"], "3a": self.ids["3"], "4": self.ids["4"]})
        self.assertEqual(str(changes), "3 with another reference, 1 with another type")
        self.assertEqual(self.edition.client.changes, [f"PATCH /v2/segmentations/s_{self.edition.id}/segments"])

    def test_split(self):
        note = [
            segment("1", ONE[:22]),
            segment("1a", ONE[22:]),
            segment("2", TWO),
            segment("3", THREE),
            segment("4", FOUR),
        ]
        changes = self.check(note, self.ids)
        self.assertEqual(changes.gone, {})
        self.assertEqual(changes.details(), ["^1: split, a part is ^1a now"])

    def test_split_into_three_with_other_lines(self):
        self.edition = Edition([segment("1", ONE + TWO, THREE)])
        note = [segment("1", ONE), segment("2", TWO), segment("3", THREE[:9], THREE[9:])]
        self.check(note, self.edition.ids)

    def test_merge_moves_the_alignments(self):
        note = [segment("1", ONE, TWO), segment("3", THREE), segment("4", FOUR)]
        changes = self.check(note, {"1": self.ids["1"], "3": self.ids["3"], "4": self.ids["4"]})
        self.assertEqual(changes.gone, {self.ids["2"]: self.ids["1"]})
        self.assertEqual(changes.details(), ["^2: merged into ^1"])
        self.assertEqual(self.edition.roots, {"1": {"1", "2"}, "3": {"3"}, "4": {"4"}})

    def test_remove(self):
        note = [segment("1", ONE), segment("3", THREE)]
        changes = self.check(note, {"1": self.ids["1"], "3": self.ids["3"]})
        self.assertEqual(changes.gone, {self.ids["2"]: None, self.ids["4"]: None})
        self.assertEqual(changes.details(), [f"^2: removed, {TWO!r}", f"^4: removed, {FOUR!r}"])
        self.assertEqual(self.edition.roots, {"1": {"1"}, "3": {"3"}})

    def test_the_next_segment_gets_the_reference_of_a_removed_one(self):
        self.check(
            [segment("1", ONE), segment("2", THREE), segment("3", FOUR)],
            {"1": self.ids["1"], "2": self.ids["3"], "3": self.ids["4"]},
        )

    def test_new_at_the_start_in_the_middle_and_at_the_end(self):
        note = [
            segment("0", "Homage!"),
            segment("1", ONE),
            segment("2", TWO),
            segment("2a", "Recite", "three times"),
            segment("3", THREE),
            segment("4", FOUR),
            segment("5", "The end."),
        ]
        changes = self.check(note, self.ids)
        self.assertEqual(str(changes), "3 new")

    def test_a_boundary_that_moves_a_little_is_no_split(self):
        note = [segment("1", ONE + " May"), segment("2", TWO[4:]), segment("3", THREE), segment("4", FOUR)]
        self.assertEqual(str(self.check(note, self.ids)), "2 with another text")

    def test_everything_at_once(self):
        note = [segment("a", "New."), segment("b", ONE[:22]), segment("c", ONE[22:], TWO), segment("d", FOUR)]
        self.check(note, {"b": self.ids["1"], "c": self.ids["2"], "d": self.ids["4"]})

    def test_tibetan_and_chinese_without_spaces(self):
        for lines in (
            ["སེམས་ཅན་ཐམས་ཅད་བདེ་བ་དང་ལྡན་པར་གྱུར་ཅིག །", "སྡུག་བསྔལ་གྱི་རྒྱུ་དང་བྲལ་བར་གྱུར་ཅིག །", "བདེ་བ་དང་མི་འབྲལ་བར་གྱུར་ཅིག །"],
            ["愿一切众生具乐及乐因，", "愿诸有情离苦及苦因。", "永不离失无苦之妙乐，"],
        ):
            self.edition = Edition([segment(str(n), line) for n, line in enumerate(lines)])
            ids = self.edition.ids
            changes = self.check(
                [segment("0", lines[0]), segment("1", lines[1], lines[2])], {"0": ids["0"], "1": ids["1"]}
            )
            self.assertEqual(changes.gone, {ids["2"]: ids["1"]})

    def test_a_change_that_failed_halfway_can_be_repeated(self):
        note = [segment("0", "Homage!"), segment("1", ONE[:22]), segment("1a", ONE[22:]), segment("2", TWO, THREE)]
        for step in ("PUT", "PATCH /v2/segmentations", "content", "POST", "PATCH /v2/segments/"):
            with self.subTest(step):
                self.setUp()
                self.edition.client.fail_at = step
                with self.assertRaises(ApiError):
                    self.edition.change(note)
                self.check(note, {"1": self.ids["1"], "2": self.ids["2"]})
                self.assertEqual(self.edition.roots, {"1": {"1"}, "2": {"2", "3"}})

    def test_random_changes(self):
        words = [f"word{n}" for n in range(200)]
        for seed in range(40):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                pieces = [" ".join(rng.choices(words, k=rng.randint(2, 9))) + " " for _ in range(rng.randint(2, 12))]
                self.edition = Edition([segment(f"r{n}", piece) for n, piece in enumerate(pieces)])
                edited = []
                for piece in pieces:
                    change = rng.random()
                    if change < 0.15:
                        continue
                    if change < 0.3:
                        middle = rng.randrange(1, len(piece))
                        edited += [piece[:middle], piece[middle:]]
                    elif change < 0.45 and edited:
                        edited[-1] += piece
                    elif change < 0.6:
                        edited += ["something quite new ", piece.replace("1", "one")]
                    else:
                        edited.append(piece)
                note = [segment(f"n{n}", piece) for n, piece in enumerate(edited or ["all new"])]
                changes = self.check(note)
                kept = {s["id"] for s in self.edition.segments}
                for old, new in changes.gone.items():
                    self.assertNotIn(old, kept)
                    self.assertTrue(new is None or new in kept)

    def test_a_long_text(self):
        rng = random.Random(1)
        lines = [" ".join(f"w{rng.randrange(900)}" for _ in range(8)) for _ in range(3000)]
        live = [{**segment(str(n), line), "id": str(n)} for n, line in enumerate(lines)]
        note = [segment(str(n), line) for n, line in enumerate(lines[:1000] + ["new"] + lines[1001:])]
        changes = Changes(live, note)
        self.assertEqual(changes.gone, {})
        self.assertEqual(text(note[1000]), "new")
        self.assertEqual(str(changes), "1 with another text")


if __name__ == "__main__":
    unittest.main()
