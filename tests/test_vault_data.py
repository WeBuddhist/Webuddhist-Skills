"""What the skill reads from the vault and writes there: keys, frontmatter and payloads."""

import os
import unittest
from unittest import mock

from support import VAULT

from webuddhist import envs, frontmatter, payloads, transliteration, vault
from webuddhist.details import differences


class EnvironmentTest(unittest.TestCase):
    def setUp(self):
        self.file = VAULT / ".env"
        self.addCleanup(self.file.unlink, missing_ok=True)
        patched = mock.patch.dict(os.environ)
        patched.start()
        self.addCleanup(patched.stop)
        for name in ("DEV_API_KEY", "TESTING_API_KEY", "PROD_API_KEY"):
            os.environ.pop(name, None)

    def test_the_urls(self):
        self.assertEqual(
            {name: env.url for name, env in envs.ENVIRONMENTS.items() if "library" in env.url},
            {
                "dev": "https://dev.library.webuddhist.com/api",
                "testing": "https://testing.library.webuddhist.com/api",
                "prod": "https://library.webuddhist.com/api",
            },
        )

    def test_every_environment_has_its_own_key(self):
        self.file.write_text('# keys\nexport DEV_API_KEY="of dev"\ntesting_api_key = of testing\nprod_api_key=\n')
        self.assertEqual(envs.get("dev").api_key(), "of dev")
        self.assertEqual(envs.get("testing").headers()["X-API-Key"], "of testing")
        with self.assertRaises(SystemExit) as raised:
            envs.get("prod")
        self.assertIn("prod_api_key", str(raised.exception))

    def test_the_shell_wins(self):
        self.file.write_text("dev_api_key=of the file\n")
        os.environ["DEV_API_KEY"] = "of the shell"
        self.assertEqual(envs.get("dev").api_key(), "of the shell")

    def test_only_a_protected_environment_has_to_be_named(self):
        envs.check_confirmed(envs.ENVIRONMENTS["dev"], None)
        envs.check_confirmed(envs.ENVIRONMENTS["prod"], "prod")
        for confirmed in (None, "dev"):
            with self.assertRaises(SystemExit):
                envs.check_confirmed(envs.ENVIRONMENTS["prod"], confirmed)


class FrontmatterTest(unittest.TestCase):
    def setUp(self):
        self.path = VAULT / "note.md"
        self.addCleanup(self.path.unlink)

    def write(self, text):
        self.path.write_bytes(text.encode())

    def test_ids_are_added_at_the_end(self):
        self.write("---\ntitle: Joy\n---\nedition_id: no field\n")
        self.assertEqual(frontmatter.write_ids(self.path, text_id="t1", edition_id="e1"), [])
        self.assertEqual(
            self.path.read_text(), "---\ntitle: Joy\ntext_id: t1\nedition_id: e1\n---\nedition_id: no field\n"
        )
        self.assertEqual(frontmatter.ids(self.path), {"text_id": "t1", "edition_id": "e1"})

    def test_an_empty_field_is_filled(self):
        self.write("---\nedition_id:\ntitle: Joy\n---\n")
        frontmatter.write_ids(self.path, edition_id="e1")
        self.assertEqual(self.path.read_text(), "---\nedition_id: e1\ntitle: Joy\n---\n")

    def test_another_id_stays_unless_it_is_gone(self):
        self.write("---\ntoc_id: a1\n---\n")
        self.assertEqual(frontmatter.write_ids(self.path, toc_id="a2"), ["toc_id"])
        self.assertEqual(frontmatter.ids(self.path), {"toc_id": "a1"})
        self.assertEqual(frontmatter.write_ids(self.path, ["a1"], toc_id="a2"), [])
        self.assertEqual(frontmatter.ids(self.path), {"toc_id": "a2"})

    def test_line_endings_stay(self):
        self.write("---\r\ntitle: Joy\r\n---\r\nText\r\n")
        frontmatter.write_ids(self.path, text_id="t1")
        self.assertEqual(self.path.read_bytes(), b"---\r\ntitle: Joy\r\ntext_id: t1\r\n---\r\nText\r\n")

    def test_only_the_line_of_the_id_changes(self):
        self.write("\ufeff---\r\ntitle: Joy\ntoc_id: a1\r\n--- \r\nText\n")
        frontmatter.write_ids(self.path, toc_id="a1", text_id="t1")
        self.assertEqual(
            self.path.read_bytes().decode(),
            "\ufeff---\r\ntitle: Joy\ntoc_id: a1\r\ntext_id: t1\r\n--- \r\nText\n",
        )
        self.assertEqual(frontmatter.read(self.path), {"title": "Joy", "toc_id": "a1", "text_id": "t1"})

    def test_what_is_no_frontmatter(self):
        for text in ("Text\n", "---\ntitle: Joy\n", "---\n- a list\n---\n"):
            self.write(text)
            with self.assertRaises(ValueError):
                frontmatter.read(self.path)


class FoldersTest(unittest.TestCase):
    def test_one_folder_or_several(self):
        with mock.patch.dict(vault.FOLDERS, {"translation": ["1-SOURCES/Translations", "3-DRAFTS"]}):
            self.assertEqual(
                vault.folders("translation"), [VAULT / "1-SOURCES" / "Translations", VAULT / "3-DRAFTS"]
            )
            self.assertEqual(vault.folders("text"), [VAULT / "1-SOURCES" / "Text"])


class DifferencesTest(unittest.TestCase):
    def test_what_only_the_library_has_stays(self):
        live = {"title": {"en": "Joy", "bo": "བདེ་བ"}, "wiki": "Q1", "license": "cc0", "alt_titles": []}
        self.assertEqual(differences(live, {"title": {"en": "Joy"}, "license": "cc-by"}), {"license": "cc-by"})

    def test_lists_in_any_order(self):
        people = [{"id": "p1", "role": "author", "name": {"en": "A"}}, {"id": "p2", "role": "translator", "name": {}}]
        note = [{"id": "p2", "role": "translator"}, {"id": "p1", "role": "author"}]
        self.assertEqual(differences({"contributions": people}, {"contributions": note}), {})
        for other in (note[:1], [*note, {"id": "p3"}], [{"id": "p2", "role": "author"}, note[1]]):
            self.assertEqual(differences({"contributions": people}, {"contributions": other}), {"contributions": other})


class PayloadTest(unittest.TestCase):
    def build(self, kind="text", name="Payload.md", **fields):
        fields = {"title": "Joy", "file_type": "root-text", "lang_tag": "en", "license": "cc0", **fields}
        path = VAULT / name
        head = "".join(f"{key}: {value}\n" for key, value in fields.items() if value)
        path.write_text(f"---\n{head}---\n\n# One ^1\n\nSome *fine* text [Ed: really]\nmore ^1-1\n", encoding="utf-8")
        self.addCleanup(path.unlink)
        self.path, self.raw = path, path.read_text()
        return path

    def test_the_names_of_the_api(self):
        path = self.build(author='"Somebody [bdrc:P1]"', category_id="c1", source="https://example.org")
        payload = payloads.build(path, "text")
        self.assertEqual(
            payload["text"],
            {
                "title": {"en": "Joy"},
                "language": "en",
                "license": "cc0",
                "category_ids": ["c1"],
                "contributions": [{"type": "person", "role": "author", "bdrc": "P1"}],
            },
        )
        self.assertEqual(payload["edition"]["metadata"], {"type": "critical", "source": "https://example.org"})
        self.assertEqual(payload["toc"], [{"sections": [{"title": {"en": "One"}, "span": {"start": 0, "end": 33}}]}])

    def test_a_translation_has_the_category_of_its_root(self):
        self.assertNotIn("category_ids", payloads.build(self.build(category_id="c1"), "translation")["text"])

    def test_an_ai_has_its_id(self):
        listed = [{"type": "ai", "ai_id": "gpt", "bdrc_id": None, "role": "translator"}]
        self.assertEqual(payloads.contributions(listed), [{"type": "ai", "id": "gpt", "role": "translator"}])

    def test_the_note_only_changes_when_it_is_sent(self):
        path = self.build()
        payloads.build(path, "text")
        self.assertEqual(path.read_text(), self.raw)
        payloads.build(path, "text", keep_edits=True)
        self.assertIn("linted: true", path.read_text())

    def test_an_error_of_the_linter(self):
        path = self.build(license=None)
        with self.assertRaisesRegex(payloads.BuildError, "license: required field missing"):
            payloads.build(path, "text")
        self.assertEqual(path.read_text(), self.raw)

    def test_the_text_for_readers(self):
        settings = {"reader_text": {"ed_note": "—", "strip_emphasis": True}}
        with mock.patch.dict(payloads.CONFIG, settings):
            payload = payloads.build(self.build(), "text")
        self.assertEqual(payload["edition"]["content"], "Some fine text —more")

    def test_a_transliteration(self):
        root = self.build(name="Root.md")
        path = self.build(name="Translit.md", file_type="transliteration", phonetics_for="zh-Hant")
        payload = transliteration.build(path, root)
        self.assertEqual(payload["edition"]["metadata"], {"type": "transliteration", "phonetics_for": "zh-Hant"})
        self.assertEqual(payload["toc"], [])
        with self.assertRaisesRegex(payloads.BuildError, "french"):
            transliteration.build(
                self.build(name="Translit 2.md", file_type="transliteration", phonetics_for="french"), root
            )

    def test_phonetics(self):
        root = self.build(name="Root.md", source="https://example.org")
        path = VAULT / "Phonetics.md"
        self.addCleanup(path.unlink)
        path.write_text(
            "---\nfile_type: edition\nlang_tag: bo-phonetics-zh\nroot_text: Root\n---\n\n![[Root#^1-1]]\n\n"
            "a *b* c ^1-1\n\n<small>[Ed: left out]</small> ^1-2\n"
        )
        raw = path.read_text()
        edition = transliteration.build(path, root)["edition"]
        self.assertEqual(edition["content"], "a b c")
        self.assertEqual(
            edition["metadata"], {"type": "transliteration", "phonetics_for": "zh", "source": "https://example.org"}
        )
        path.write_text(raw + "\nsome text [Ed: and a note] ^1-3\n")
        with self.assertRaisesRegex(payloads.BuildError, "editorial note"):
            transliteration.build(path, root)


if __name__ == "__main__":
    unittest.main()
