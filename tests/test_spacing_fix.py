import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import VAULT, FakeLibrary, run

import spacing_fix
from webuddhist import envs
from webuddhist.api import ApiError
from webuddhist.segments import references

WORDS = """all beings being happiness causes the and of in is golden light shines mountain great peace with whom take
refuge true friend wheels fire forth like lotus over hill""".split()


def use_words(test, words=WORDS):
    """Use these instead of the word list of the computer."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as file:
        file.write("\n".join(words))
    test.addCleanup(Path(file.name).unlink)
    patched = mock.patch.object(spacing_fix, "DICT_PATHS", (file.name,))
    patched.start()
    test.addCleanup(patched.stop)


class DetectorTest(unittest.TestCase):
    def setUp(self):
        use_words(self)

    def find(self, line, *others):
        """The line after each issue, with its categories."""
        return [
            (issue["line_after"], issue["categories"], issue["confidence"])
            for issue in spacing_fix.Detector([line, *others]).issues(line)
        ]

    def test_a_line_without_errors(self):
        for line in ("The golden light shines over the hill.", "“Who?” he said: 3,000 wheels—and fire!", "Oṃ āḥ hūṃ"):
            self.assertEqual(self.find(line), [], line)

    def test_each_category(self):
        for line, fixed, category, confidence in (
            ("The friend in whomI take refuge", "The friend in whom I take refuge", "camel_join", "high"),
            ("OĀryā the great", "O Āryā the great", "camel_join", "high"),
            ("golden wheels,fire and light", "golden wheels, fire and light", "punct_no_space", "high"),
            ("the golden light.The mountain", "the golden light. The mountain", "punct_no_space", "high"),
            ("the causes ofthe light", "the causes of the light", "word_join", "high"),
            ("the golden lotuslight shines", "the golden lotus light shines", "word_join", "review"),
            ("the golden   light", "the golden light", "double_space", "high"),
            ("the golden light , and peace", "the golden light, and peace", "space_before_punct", "high"),
            ("the golden light ", "the golden light", "edge_space", "review"),
            ("the golden\u00a0light", "the golden light", "odd_space", "review"),
            ("the golden\u200blight", "the goldenlight", "odd_space", "review"),
            ("the light— and peace—all", "the light—and peace—all", "dash_spacing", "review"),
        ):
            with self.subTest(line):
                self.assertEqual(self.find(line, "lotus light a—b"), [(fixed, [category], confidence)])

    def test_errors_in_the_same_words_are_one_issue(self):
        self.assertEqual(
            self.find("the light,ofthe  mountain"),
            [("the light, of the mountain", ["double_space", "punct_no_space", "word_join"], "high")],
        )

    def test_two_errors_in_a_line_are_two_issues(self):
        first, second = spacing_fix.Detector(["a"]).issues("golden ofthe and light ofthe hill")
        self.assertEqual(
            [(i["original"], i["proposed"], i["line_offset"], i["line_after"]) for i in (first, second)],
            [
                ("ofthe", "of the", 7, "golden of the and light ofthe hill"),
                ("ofthe", "of the", 23, "golden ofthe and light of the hill"),
            ],
        )

    def test_mantras_and_names_are_left_alone(self):
        self.assertEqual(self.find("tadyathā ofthe gate gate pāragate"), [])
        self.assertEqual(self.find("the great Lotuslight shines", "lotus light"), [])


class CommandTest(unittest.TestCase):
    """An edition with errors in two segments, in a heading, and in the title."""

    def setUp(self):
        use_words(self)
        FakeLibrary.instances = {}
        patched = mock.patch.object(spacing_fix, "Client", FakeLibrary.of)
        patched.start()
        self.addCleanup(patched.stop)
        self.client = FakeLibrary.of(envs.get("away"))
        self.note = VAULT / "1-SOURCES" / "Light.md"
        self.note.write_text(
            """\
---
title: The light ofthe mountain
---

# The light ofthe mountain ^1

# The friend,golden ^2

![[Root#^1]]

The golden light ofthe mountain
shines  over *the hill*,like fire. ^1

The peace of the mountain. ^2

The friend in whomI take refuge. ^3
""",
            encoding="utf-8",
        )
        lines = [
            ["The golden light ofthe mountain", "shines  over the hill,like fire."],
            ["The peace of the mountain."],
            ["The friend in whomI take refuge."],
        ]
        content, segments = "", []
        for n, segment in enumerate(lines, 1):
            spans = []
            for line in segment:
                spans.append({"start": len(content), "end": len(content) + len(line)})
                content += line
            segments.append({"reference": str(n), "type": "verse", "lines": spans})
        text = {"title": {"en": "The light ofthe mountain"}, "language": "en"}
        text_id = self.client.create_text(text)["id"]
        body = {"content": content, "metadata": {"type": "critical"}, "segmentation": {"segments": segments}}
        self.edition_id = self.client.create_edition(text_id, body)["id"]
        self.client.create_annotations(
            self.edition_id,
            "table-of-contents",
            {
                "sections": [
                    {
                        "title": {"en": "The light ofthe mountain"},
                        "subsections": [
                            {"title": {"en": "The friend,golden"}, "subsections": []},
                        ],
                    },
                ]
            },
        )
        ledger = VAULT / "4-SYSTEM/ledgers/away/texts.json"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(json.dumps({"1-SOURCES/Light.md": {"edition_id": self.edition_id}}))
        self.map = spacing_fix.OUT_DIR / "Light.spacing-map.json"
        for file in (self.note, ledger):
            self.addCleanup(file.unlink)
        self.addCleanup(self.map.unlink, missing_ok=True)

    def run_command(self, command, *arguments, code=None):
        with mock.patch("sys.argv", ["spacing_fix.py", command, *map(str, arguments)]):
            output, returned = run(lambda _: spacing_fix.main())
        if code is None:
            self.assertIsNone(returned, output)
        else:
            self.assertIn(code, str(returned))
        return output

    def scan(self):
        self.run_command("scan", self.note, "--env", "away")
        self.client.changes.clear()
        return self.issues

    @property
    def issues(self):
        return json.loads(self.map.read_text())["issues"]

    @property
    def lines(self):
        return [segment["text_lines"] for segment in self.client.segments(self.edition_id)]

    def test_scan(self):
        issues = self.scan()
        self.assertEqual(
            [(i["id"], i.get("where") or (i["segment"], i["line"]), i["original"]) for i in issues],
            [
                ("S001", ("1", 0), "ofthe"),
                ("S002", ("1", 1), "shines  over"),
                ("S003", ("1", 1), "hill,like"),
                ("S004", ("3", 0), "whomI"),
                ("S005", "text, table of contents", "ofthe"),
                ("S006", "table of contents", "friend,golden"),
            ],
        )
        report = self.map.with_suffix(".md").read_text()
        self.assertIn(
            "| S002 | ^1 line 1 | double_space | high | `shines  over` | `shines over` | pending | open |", report
        )
        self.assertEqual(self.client.changes, [])

    def test_only_approved_issues_are_sent(self):
        self.scan()
        before = (
            references(self.client.segments(self.edition_id)),
            [s["id"] for s in self.client.segments(self.edition_id)],
        )
        self.assertIn("Nothing sent", self.run_command("apply", self.map, "--yes"))
        self.run_command("decide", self.map, "--approve", "S001,S002", "S003", "--reject", "S004")
        output = self.run_command("apply", self.map)
        self.assertIn("3 approved issues in 1 segments", output)
        self.assertIn("Nothing sent. Add --yes", output)
        self.assertEqual(self.client.changes, [])
        self.assertIn("fixes on the library: 3 of 3", self.run_command("apply", self.map, "--yes"))
        self.assertEqual(
            self.lines,
            [
                ["The golden light of the mountain", "shines over the hill, like fire."],
                ["The peace of the mountain."],
                ["The friend in whomI take refuge."],
            ],
        )
        segments = self.client.segments(self.edition_id)
        self.assertEqual((references(segments), [s["id"] for s in segments]), before)
        self.assertEqual(self.client.changes, [f"PATCH /v2/segments/{segments[0]['id']}"])
        self.assertEqual([i["status"] for i in self.issues], ["fixed"] * 3 + ["open"] * 3)

    def test_it_goes_on_after_a_failure(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "high")
        last = self.client.segments(self.edition_id)[2]["id"]
        self.client.fail_at = f"PATCH /v2/segments/{last}"
        with self.assertRaises(ApiError):
            self.run_command("apply", self.map, "--yes")
        self.assertEqual([i["status"] for i in self.issues], ["fixed"] * 3 + ["open"] * 3)
        self.assertIn("fixes on the library: 4 of 4", self.run_command("apply", self.map, "--yes"))
        self.assertEqual(len(self.client.changes), 2)

    def test_a_segment_that_changed_since_the_scan(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "high")
        segment = self.client.editions[self.edition_id]["segments"][2]
        segment["text_lines"] = ["My friend in whomI take refuge."]
        self.run_command("apply", self.map, "--yes", code="S004: ^3 line 0 isn't what was scanned anymore")
        self.assertEqual(self.client.changes, [])
        self.scan()
        self.assertEqual([i["decision"] for i in self.issues], ["approved"] * 6)
        self.run_command("apply", self.map, "--yes")
        self.assertEqual(self.lines[2], ["My friend in whom I take refuge."])

    def test_scan_keeps_what_was_decided(self):
        self.scan()
        self.run_command(
            "decide",
            self.map,
            "--approve",
            "S001",
            "--reject",
            "S004",
            "--set",
            "S002=shone over",
            "--comment",
            "S002=In the past",
        )
        self.run_command("apply", self.map, "--yes")
        self.client.editions[self.edition_id]["segments"][0]["text_lines"][1] = "It shines  over the hill, like fire."
        issues = self.scan()
        self.assertEqual(
            [(i["id"], i["decision"], i["status"]) for i in issues[:4]],
            [
                ("S001", "approved", "fixed"),
                ("S002", "pending", "open"),
                ("S003", "pending", "gone"),
                ("S004", "rejected", "open"),
            ],
        )
        self.assertEqual((issues[1]["proposed"], issues[1]["comment"]), ("shone over", "In the past"))
        self.assertEqual(issues[1]["line_after"], "It shone over the hill, like fire.")

    def test_an_error_that_comes_back_is_a_new_issue(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "S004")
        self.run_command("apply", self.map, "--yes")
        self.client.editions[self.edition_id]["segments"][2]["text_lines"] = ["The friend in whomI take refuge."]
        self.assertIn("MISSING S004", self.run_command("verify", self.map))
        issues = self.scan()
        self.assertEqual(
            [(i["id"], i["decision"], i["status"]) for i in issues if i["original"] == "whomI"],
            [("S004", "approved", "fixed"), ("S007", "pending", "open")],
        )

    def test_add(self):
        self.scan()
        arguments = "--segment", "2", "--line", "0", "--original", "peace", "--proposed", "great peace"
        self.run_command("add", self.map, *arguments, "--comment", "A reader found it")
        issue = self.issues[-1]
        self.assertEqual(
            (issue["id"], issue["line_after"], issue["decision"]),
            ("S007", "The great peace of the mountain.", "pending"),
        )
        self.run_command("decide", self.map, "--approve", "S007")
        self.run_command("apply", self.map, "--yes")
        self.assertEqual(self.lines[1], ["The great peace of the mountain."])

    def test_add_what_is_not_there(self):
        self.scan()
        for segment, line, original, message in (
            ("9", "0", "peace", "no line 0 in segment ^9"),
            ("2", "1", "peace", "no line 1 in segment ^2"),
            ("2", "-1", "peace", "no line -1 in segment ^2"),
            ("2", "0", "x", "occurs 0 times"),
            ("2", "0", "o", "occurs 2 times"),
        ):
            self.run_command(
                "add",
                self.map,
                "--segment",
                segment,
                f"--line={line}",
                "--original",
                original,
                "--proposed",
                "y",
                code=message,
            )
        self.assertEqual(len(self.issues), 6)

    def test_issues_that_overlap(self):
        self.scan()
        self.run_command(
            "add", self.map, "--segment", "3", "--line", "0", "--original", "in whomI", "--proposed", "in whom"
        )
        self.run_command("decide", self.map, "--approve", "S004,S007")
        self.run_command("apply", self.map, "--yes", code="overlaps with another approved issue")
        self.assertEqual(self.client.changes, [])

    def test_an_unknown_issue(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "S099", code="unknown issue id: S099")

    def test_the_note_and_the_titles(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "all")
        before = self.note.read_text()
        self.assertIn("5 fixed, 1 need a hand\n  S003 ^1 line 1: 'hill,like'", self.run_command("note", self.map))
        self.assertEqual(self.note.read_text(), before)
        output = self.run_command("note", self.map, "--write")
        self.assertIn("-# The friend,golden ^2\n+# The friend, golden ^2\n", output)
        self.assertEqual(
            self.note.read_text(),
            """\
---
title: The light of the mountain
---

# The light of the mountain ^1

# The friend, golden ^2

![[Root#^1]]

The golden light of the mountain
shines over *the hill*,like fire. ^1

The peace of the mountain. ^2

The friend in whom I take refuge. ^3
""",
        )
        self.assertIn("(no changes)\n\n0 fixed, 1 need a hand", self.run_command("note", self.map, "--write"))
        output = self.run_command("apply", self.map, "--yes")
        self.assertEqual(output.count("  OPEN "), 2)
        next(iter(self.client.texts.values()))["title"] = {"en": "The light of the mountain"}
        self.assertIn("OPEN S005", self.run_command("verify", self.map))
        self.client.annotations["table-of-contents"].clear()
        self.assertNotIn("OPEN", self.run_command("verify", self.map))
        self.assertEqual([i["status"] for i in self.issues], ["fixed"] * 6)

    def test_the_rest_of_the_note_stays(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "all")
        before = self.note.read_bytes().replace(b"\n---\n", b"\n--- \n").replace(b"\n", b"\r\n")
        self.note.write_bytes(before)
        self.assertIn("5 fixed, 1 need a hand", self.run_command("note", self.map, "--write"))
        for old, new in (
            (b"ofthe", b"of the"),
            (b"friend,golden", b"friend, golden"),
            (b"shines  over", b"shines over"),
            (b"whomI", b"whom I"),
        ):
            before = before.replace(old, new)
        self.assertEqual(self.note.read_bytes(), before)

    def test_a_copy_without_block_ids(self):
        self.scan()
        self.run_command("decide", self.map, "--approve", "high")
        copy = self.note.with_name("Copy.md")
        self.addCleanup(copy.unlink)
        copy.write_text(
            "The golden light ofthe mountain\n\nshines  over the hill,like fire.\n\n"
            "The friend in whomI take refuge.\nThe friend in whomI take refuge.\n"
        )
        output = self.run_command("note", self.map, "--file", copy, "--write")
        self.assertIn("3 fixed, 3 need a hand", output)
        self.assertIn("S004 ^3 line 0: 'whomI' isn't there exactly once", output)
        self.assertEqual(
            copy.read_text(),
            "The golden light of the mountain\n\nshines over the hill, like fire.\n\n"
            "The friend in whomI take refuge.\nThe friend in whomI take refuge.\n",
        )

    def test_a_protected_environment(self):
        FakeLibrary.instances["guarded"] = self.client
        self.scan()
        m = json.loads(self.map.read_text())
        self.map.write_text(json.dumps({**m, "env": "guarded"}))
        self.run_command("decide", self.map, "--approve", "high")
        self.run_command("apply", self.map, "--yes", code="--confirm guarded")
        self.assertEqual(self.client.changes, [])
        self.run_command("apply", self.map, "--yes", "--confirm", "guarded")
        self.assertEqual(len(self.client.changes), 2)

    def test_a_note_that_is_not_on_the_library(self):
        self.run_command("scan", self.note, "--env", "home", code="Light.md has no edition on home")
        self.run_command("scan", self.note.with_name("Other.md"), "--env", "away", code="no note at")


if __name__ == "__main__":
    unittest.main()
