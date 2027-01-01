"""library.py for recitations."""

import json
import unittest
from unittest import mock

from support import VAULT, FakeLibrary, run

import library
from webuddhist import audio, envs

CUES = [
    {"start_ms": 0, "end_ms": 900, "span": {"start": 0, "end": 9}},
    {"start_ms": 900, "end_ms": 1500, "span": {"start": 9, "end": 20}},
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
        self.file = VAULT / "recitation.mp3"
        self.file.write_bytes(b"sound")
        self.path = VAULT / "1-SOURCES/Audio/Joy/audio/recitation.md"
        self.lint = {
            "text_id": self.text_id,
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
                    "metadata": {"edition_id": "e1", "version": "slow"},
                }
            ],
            "cues": CUES,
        }
        self.write()

    def clean(self):
        for path in [*(VAULT / "1-SOURCES").rglob("*.md"), *(VAULT / "4-SYSTEM/ledgers").rglob("*.json"), self.file]:
            path.unlink()

    def write(self, path=None, **note):
        path = path or self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": "joy-somebody", "artist": "p1", "lint": self.lint, **note}))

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
        self.assertEqual((recording["edition_id"], recording["version"], recording["cues"]), ("e1", "slow", CUES))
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
        self.client.create_recording(self.entry["audio_id"], {"metadata": {"edition_id": "e1"}, "file": "a"})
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
        self.lint["cues"] = CUES[:1]
        self.write()
        self.assertEqual(self.flags().keys(), {"cues-changed"})
        self.run_audio("push", "--only", "cues", "--yes")
        self.assertEqual(self.flags(), {"ok": ""})
        self.lint["cues"] = []
        self.write()
        self.assertEqual(self.flags().keys(), {"cues-extra"})
        self.run_audio("delete", "--only", "cues", "--yes")
        self.assertEqual(self.flags(), {"ok": ""})

    def test_replace(self):
        for flag, name, change in (
            ("file-changed", "file", {"sha256": "two"}),
            ("recording-edition", "edition", {"metadata": {"edition_id": "e2"}}),
        ):
            with self.subTest(name):
                self.push()
                old = self.entry["recording_id"]
                self.lint["recordings"][0].update(change)
                self.write()
                self.assertEqual(self.flags().keys(), {flag})
                self.lint["cues"] = CUES[:1]
                self.write()
                self.assertIn("has to be replaced", self.run_audio("push", "--yes"))
                self.run_audio("replace", "--yes")
                self.assertEqual(self.flags(), {"ok": ""})
                [(id, recording)] = self.client.recordings.items()
                self.assertNotEqual(id, old)
                self.assertEqual(recording["cues"], CUES[:1])
                self.lint["cues"] = CUES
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
