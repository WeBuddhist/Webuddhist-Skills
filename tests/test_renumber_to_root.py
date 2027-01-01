import unittest
from unittest import mock

from support import FakeLibrary, run

import renumber_to_root
from test_library_texts import NotesTest
from webuddhist.api import ApiError

REFERENCES = {"a": "1-1", "b": "1-2", "c": "2-1", "d": "2-2"}


class RenumberTest(NotesTest):
    """The translation has other block ids than its root, and transclusions that say what belongs together."""

    def setUp(self):
        super().setUp()
        patched = mock.patch.object(renumber_to_root, "Client", FakeLibrary.of)
        patched.start()
        self.addCleanup(patched.stop)
        body = self.translation.read_text()
        for own, reference in REFERENCES.items():
            body = body.replace(f" ^{reference}\n", f" ^{own}\n")
            start = body.rindex("\n\n", 0, body.index(f" ^{own}\n"))
            body = f"{body[:start]}\n\n![[Root#^{reference}]]{body[start:]}"
        self.translation.write_text(body)
        self.push_all()

    def renumber(self, *arguments, env="away"):
        output, code = run(renumber_to_root.main, self.translation, "--env", env, *arguments)
        self.assertIsNone(code, output)
        return output

    def test_the_library_and_the_note(self):
        ids, note = list(self.segment_ids("translation").values()), self.translation.read_text()
        self.assertIn("Joy: 4 segments on the library, and 4 block ids in the note\nNothing changed.", self.renumber())
        self.assertEqual((self.client().changes, self.translation.read_text()), ([], note))
        self.assertEqual(self.renumber("--yes"), "Joy: 4 segments on the library, and 4 block ids in the note\n")
        self.assertEqual(list(self.segment_ids("translation").items()), list(zip(REFERENCES.values(), ids)))
        self.assertIn("# First ^1\n", self.translation.read_text())
        self.check_ok("translation")
        self.assertEqual(self.renumber("--yes"), "Joy: 0 segments on the library, and 0 block ids in the note\n")

    def test_line_endings_stay(self):
        before = self.translation.read_bytes().replace(b"\n", b"\r\n")
        self.translation.write_bytes(before)
        self.assertIn("4 block ids in the note", self.renumber("--yes"))
        after = self.translation.read_bytes()
        for own, reference in REFERENCES.items():
            before = before.replace(f" ^{own}\r\n".encode(), f" ^{reference}\r\n".encode())
        self.assertEqual(after, before)

    def test_a_second_environment(self):
        self.push_all("home")
        self.renumber("--yes")
        self.assertEqual(
            self.renumber("--yes", env="home"), "Joy: 4 segments on the library, and 0 block ids in the note\n"
        )
        self.check_ok("translation", env="home")

    def test_it_goes_on_after_a_failure(self):
        self.client().fail_at = "PATCH"
        with self.assertRaises(ApiError):
            self.renumber("--yes")
        self.renumber("--yes")
        self.check_ok("translation")

    def test_a_pair_is_missing(self):
        for pairs in self.client().alignments.values():
            pairs.pop()
        self.assertIn("skipped: the alignment doesn't pair every segment", self.renumber("--yes"))
        self.client().alignments.clear()
        self.assertIn("skipped: it isn't aligned", self.renumber("--yes"))

    def test_a_note_that_changed(self):
        self.edit(self.translation, (" ^d\n", " ^e\n"))
        self.assertIn("skipped: its block ids aren't the references", self.renumber("--yes"))
        self.assertEqual(self.client().changes, [])

    def test_not_on_this_environment(self):
        self.assertIn("isn't on home", self.renumber(env="home"))

    def test_a_protected_environment(self):
        _, code = run(renumber_to_root.main, self.translation, "--env", "guarded", "--yes")
        self.assertIn("--confirm guarded", code)


if __name__ == "__main__":
    unittest.main()
