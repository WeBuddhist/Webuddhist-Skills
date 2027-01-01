"""library.py for recitations."""

import json
import unittest
from unittest import mock

from support import VAULT, FakeLibrary, run

import library
from webuddhist import audio, envs

ROOT = {
    "1-0": "Joy",
    "1-1": "May all beings\nbe happy.",
    "1-2": "May they be\u00a0well.",
    "1-3": "May they be at ease.",
}
TIMED = [
    {"ref": "1-1", "start_ms": 0, "end_ms": 900, "line": 1},
    {"ref": "1-2", "start_ms": 900, "end_ms": 1500, "line": 2},
]
CUES = [
    {"start_ms": 0, "end_ms": 900, "span": {"start": 3, "end": 26}},
    {"start_ms": 900, "end_ms": 1500, "span": {"start": 26, "end": 43}},
]


class AudioTest(unittest.TestCase):
    def setUp(self):
        FakeLibrary.instances = {}
        patched = mock.patch.object(library, "Client", FakeLibrary.of)
        patched.start()
        self.addCleanup(patched.stop)
        self.addCleanup(self.clean)
        self.client = FakeLibrary.of(envs.get("away"))
        self.text_id = self.client.create_text({"title": {"en": "Joy"}, "language": "en"})["id"]
        self.edition_id = self.create_edition(ROOT)
        self.file = VAULT / "recitation.mp3"
        self.file.write_bytes(b"sound")
        self.path = VAULT / "1-SOURCES/Audio/Joy/audio/recitation.md"
        self.lint = {
            "text_id": self.text_id,
            "edition_id": self.edition_id,
            "audio_input": {
                "title": {"en": "Joy"},
                "contributions": [
                    {"type": "person", "role": "reciter", "bdrc_id": "P1", "id": None},
                ],
            },
            "recordings": [
                {
                    "file": str(self.file),
                    "sha256": "one",
                    "size_bytes": 5,
                    "content_type": "audio/mpeg",
                    "metadata": {"edition_id": self.edition_id, "version": "slow"},
                }
            ],
            "cue_sources": TIMED,
        }
        self.write()

    def create_edition(self, blocks):
        content, segments = "", []
        for reference, text in blocks.items():
            lines = []
            for line in text.split("\n"):
                lines.append({"start": len(content), "end": len(content) + len(line)})
                content += line
            segments.append({"reference": reference, "type": "verse", "lines": lines})
        body = {"metadata": {"type": "critical"}, "content": content, "segmentation": {"segments": segments}}
        return self.client.create_edition(self.text_id, body)["id"]

    def clean(self):
        for path in [*(VAULT / "1-SOURCES").rglob("*.md"), *(VAULT / "4-SYSTEM/ledgers").rglob("*.json"), self.file]:
            path.unlink()

    def write(self, path=None, **note):
        path = path or self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": "joy-somebody", "artist": "p1", "root": ROOT, "lint": self.lint, **note}))

    def run_audio(self, command, *arguments, code=0):
        output, returned = run(library.main, "audio", command, self.path.parents[2], *arguments, "--env", "away")
        self.assertEqual(returned == 0, code == 0, f"{output}{returned}")
        return f"{output}{returned}"

    def flags(self, path=None):
        items = audio.assess_all([self.path.parents[2]], audio.Library(envs.get("away"), self.client))
        return next(item for item in items if item.path == (path or self.path)).flags

    def push(self):
        self.run_audio("push", "--yes")
        self.client.changes.clear()

    @property
    def entry(self):
        return json.loads((VAULT / "4-SYSTEM/ledgers/away/audio.json").read_text())["joy-somebody"]

    def test_push(self):
        output = self.run_audio("push")
        self.assertIn("send recitation.mp3  (0.0 MB)", output)
        self.assertEqual(self.client.audios, {})
        self.push()
        self.assertEqual(self.flags(), {"ok": ""})
        [recording] = self.client.recordings.values()
        self.assertEqual((recording["edition_id"], recording["version"]), (self.edition_id, "slow"))
        self.assertEqual(recording["cues"], CUES)
        [live] = self.client.audios.values()
        self.assertEqual(live["contributions"], [{"type": "person", "role": "reciter", "bdrc": "P1"}])
        self.assertEqual(
            self.entry,
            {
                "audio_id": live["id"],
                "recording_id": recording["id"],
                "sha256": "one",
                "file": str(self.file),
                "note": "1-SOURCES/Audio/Joy/audio/recitation.md",
            },
        )
        self.run_audio("push", "--yes")
        self.assertEqual(self.client.changes, [])

    def test_a_push_that_failed_halfway_goes_on(self):
        self.client.fail_at = "/recordings"
        self.assertIn("FAILED", self.run_audio("push", "--yes", code=1))
        self.assertEqual(self.flags().keys(), {"partial"})
        self.client.fail_at = "/cues"
        self.run_audio("push", "--yes", code=1)
        self.assertEqual(self.flags().keys(), {"cues-pending"})
        self.run_audio("push", "--yes")
        self.assertEqual(self.flags(), {"ok": ""})
        self.assertEqual((len(self.client.audios), len(self.client.recordings)), (1, 1))

    def test_a_recording_whose_answer_was_lost(self):
        self.client.fail_at = "/recordings"
        self.run_audio("push", "--yes", code=1)
        self.client.create_recording(self.entry["audio_id"], {"metadata": {"edition_id": self.edition_id}, "file": "a"})
        self.assertEqual(self.flags().keys(), {"partial", "extra-recordings"})
        self.assertIn("check by hand", self.run_audio("push", "--yes"))
        self.assertEqual(len(self.client.recordings), 1)

    def test_a_text_that_is_not_there(self):
        self.lint["text_id"] = "t9"
        self.write()
        self.assertEqual(self.flags().keys(), {"text-not-on-env"})

    def test_details(self):
        self.push()
        self.lint["audio_input"]["title"] = {"en": "Happiness"}
        self.lint["recordings"][0]["metadata"]["version"] = "fast"
        self.write()
        self.assertEqual(self.flags(), {"audio-details": "title", "recording-details": "version"})
        self.run_audio("update", "--yes")
        self.assertEqual(self.flags(), {"ok": ""})
        self.assertEqual(len(self.client.changes), 2)

    def test_cues(self):
        self.push()
        self.lint["cue_sources"] = TIMED[:1]
        self.write()
        self.assertEqual(self.flags().keys(), {"cues-changed"})
        self.run_audio("push", "--only", "cues", "--yes")
        self.assertEqual(self.flags(), {"ok": ""})
        self.lint["cue_sources"] = []
        self.write()
        self.assertEqual(self.flags().keys(), {"cues-extra"})
        self.run_audio("delete", "--only", "cues", "--yes")
        self.assertEqual(self.flags(), {"ok": ""})

    def test_a_block_that_is_recited_twice(self):
        self.lint["cue_sources"] = [TIMED[0], {**TIMED[0], "start_ms": 900, "end_ms": 1500}]
        self.write()
        self.push()
        [recording] = self.client.recordings.values()
        self.assertEqual(recording["cues"], [CUES[0], {**CUES[0], "start_ms": 900, "end_ms": 1500}])
        self.assertEqual(self.flags(), {"ok": ""})

    def test_the_edition_has_to_have_the_recited_blocks(self):
        moved = {"1-0": "Joy", "1-1": "A new verse.", "1-2": ROOT["1-1"], "1-3": ROOT["1-2"]}
        for name, blocks, missing in (
            ("another text", {**ROOT, "1-2": "May they be healthy."}, "^1-2"),
            ("no such block", {"1-0": "Joy", "1-1": ROOT["1-1"]}, "^1-2"),
            ("moved by a new block", moved, "^1-1, ^1-2"),
            ("no segments", {}, "^1-1, ^1-2"),
        ):
            with self.subTest(name):
                self.lint["edition_id"] = self.create_edition(blocks)
                self.write()
                problem = f"edition {self.lint['edition_id']} doesn't have this text at {missing}"
                self.assertEqual(self.flags(), {"root-outdated": problem})
                output = self.run_audio("push", "--yes")
                self.assertIn(problem, output)
                self.assertEqual(self.client.audios, {})
        self.assertIn("update the root text first", self.run_audio("status"))

    def test_markup_of_the_note_is_not_in_the_edition(self):
        marked = {"1-1": "May *all* beings[^1]\nbe happy. [Ed: twice]", "1-2": "<small>May they be well.</small>"}
        self.write(root={**ROOT, **marked})
        self.assertEqual(self.flags(), {"new": ""})
        self.push()
        [recording] = self.client.recordings.values()
        self.assertEqual(recording["cues"], CUES)

    def test_a_block_that_the_note_of_the_root_does_not_have(self):
        self.write(root={"1-1": ROOT["1-1"]})
        self.assertEqual(self.flags().keys(), {"root-outdated"})

    def test_only_recited_blocks_have_to_be_in_the_edition(self):
        self.lint["edition_id"] = self.create_edition({**ROOT, "1-3": "Something else."})
        self.write()
        self.assertEqual(self.flags(), {"new": ""})

    def test_the_edition_is_read_once_for_all_its_recitations(self):
        for name in ("second", "third"):
            self.write(self.path.with_name(f"{name}.md"), key=f"joy-{name}")
        with mock.patch.object(self.client, "segments", wraps=self.client.segments) as segments:
            self.flags()
        segments.assert_called_once_with(self.edition_id)

    def test_without_cues_the_edition_is_not_read(self):
        self.lint["cue_sources"] = []
        self.write()
        with mock.patch.object(self.client, "segments") as segments:
            self.assertEqual(self.flags(), {"new": ""})
        segments.assert_not_called()

    def test_replace(self):
        other = self.create_edition({"1-1": ROOT["1-1"], "1-2": ROOT["1-2"]})
        for flag, name, change in (
            ("file-changed", "file", {"sha256": "two"}),
            ("recording-edition", "edition", {"metadata": {"edition_id": other}}),
        ):
            with self.subTest(name):
                self.push()
                old = self.entry["recording_id"]
                self.lint["recordings"][0].update(change)
                self.write()
                self.assertEqual(self.flags().keys(), {flag})
                self.lint["cue_sources"] = TIMED[:1]
                self.write()
                self.assertIn("has to be replaced", self.run_audio("push", "--yes"))
                self.run_audio("replace", "--yes")
                self.assertEqual(self.flags(), {"ok": ""})
                [(id, recording)] = self.client.recordings.items()
                self.assertNotEqual(id, old)
                self.assertEqual(recording["cues"], CUES[:1])
                self.lint["cue_sources"] = TIMED
                self.write()

    def test_replace_without_the_file(self):
        self.push()
        self.lint["recordings"][0].update(sha256=None, file=None, metadata={"edition_id": "e2"})
        self.write()
        self.assertIn("its file isn't here", self.run_audio("replace", "--yes"))
        self.assertEqual(self.client.changes, [])

    def test_delete(self):
        self.push()
        self.assertIn("409", self.run_audio("delete", "--only", "audio", "--yes", code=1))
        self.run_audio("delete", "--only", "cues,recording,audio", "--yes")
        self.assertEqual((self.client.audios, self.client.recordings), ({}, {}))
        self.assertEqual(self.flags(), {"new": ""})

    def test_gone(self):
        self.push()
        self.client.recordings.clear()
        next(iter(self.client.audios.values()))["recordings"] = []
        self.assertEqual(self.flags().keys(), {"gone"})
        self.client.audios.clear()
        self.assertEqual(self.flags().keys(), {"gone"})

    def test_a_note_with_an_error(self):
        self.lint["errors"] = [{"code": "mapping", "message": "no such block"}]
        self.lint["recordings"] *= 2
        self.write()
        self.assertEqual(self.flags(), {"blocked": "[mapping] no such block; it has 2 recordings, and not one"})
        self.assertIn("blocked", self.run_audio("push", "--yes"))

    def test_only_one_of_two_notes_for_the_same_recitation(self):
        other = self.path.with_name("another.md")
        self.write(other)
        self.assertEqual(self.flags(), {"twin": "1-SOURCES/Audio/Joy/audio/another.md has the same text and artist"})
        self.assertEqual(self.flags(other), {"new": ""})
        self.push()
        self.assertEqual(len(self.client.audios), 1)
        self.assertEqual(self.flags().keys(), {"twin"})
        self.assertEqual(self.flags(other), {"ok": ""})

    def test_the_same_note_as_on_another_environment_is_chosen(self):
        self.write(self.path.with_name("another.md"))
        ledger = VAULT / "4-SYSTEM/ledgers/home/audio.json"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(
            json.dumps({"joy-somebody": {"audio_id": "u1", "note": "1-SOURCES/Audio/Joy/audio/recitation.md"}})
        )
        self.assertEqual(self.flags(), {"new": ""})

    def test_one_artist(self):
        self.assertIn("Notes on away: 1", self.run_audio("status", "--artist-op", "p1"))
        self.assertNotIn("Notes on away", self.run_audio("status", "--artist-op", "p2"))


if __name__ == "__main__":
    unittest.main()
