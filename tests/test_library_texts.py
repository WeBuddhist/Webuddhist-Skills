"""library.py for root texts, translations, commentaries and transliterations."""

import json
import unittest
from unittest import mock

from support import VAULT, FakeLibrary, run, run_tool

import library
from webuddhist import frontmatter
from webuddhist.api import ApiError

ROOT = """\
# First ^1

May all beings have happiness and its causes,
May they be free of suffering and its causes. ^1-1

<small>Recite three times.</small> ^1-2

# Second ^2

May they never be parted from sorrowless bliss,
May they dwell in equanimity, without near and far. ^2-1

In the Buddha, the Dharma and the Sangha,
I take refuge until enlightenment. ^2-2
"""
COMMENTARY = """\
The prayer starts with every being. ^1

![[Root#^1-1]]

![[Root#^1-2]]

It asks for happiness. ^2

![[Root#^2-1]]

It ends with bliss. ^3
"""


class NotesTest(unittest.TestCase):
    """A root text with a translation, a commentary and a transliteration."""

    def setUp(self):
        FakeLibrary.instances = {}
        for patch in (mock.patch.object(library, "Client", FakeLibrary.of), mock.patch("subprocess.run", run_tool)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.clean)
        self.root = self.write(
            "Text/Root",
            ROOT,
            title="Root",
            file_type="root-text",
            category_id="c1",
            author='"Somebody [bdrc:P1]"',
            source="https://example.org/root",
        )
        link = '"[[1-SOURCES/Text/Root]]"'
        self.translation = self.write(
            "Translations/Joy",
            ROOT.replace("May", "Dass"),
            title="Freude",
            file_type="translation",
            lang_tag="de",
            root_text=link,
        )
        self.commentary = self.write(
            "Commentaries/On joy", COMMENTARY, title="On joy", file_type="commentary", category_id="c2", root_text=link
        )
        self.phonetics = self.write(
            "Transliteration/Joy",
            ROOT.replace("May", "Mé"),
            title="Phonetics",
            file_type="transliteration",
            phonetics_for="fr",
            transliteration_of=link,
            source="https://example.org/phonetics",
        )
        self.notes = {
            "text": self.root,
            "translation": self.translation,
            "commentary": self.commentary,
            "transliteration": self.phonetics,
        }

    def clean(self):
        for path in [
            *(VAULT / "1-SOURCES").rglob("*.md"),
            *(VAULT / "4-SYSTEM/ledgers").rglob("*.json"),
            *(VAULT / "4-SYSTEM/reports").rglob("*.*"),
        ]:
            path.unlink()

    def write(self, name, body, **fields):
        path = VAULT / "1-SOURCES" / f"{name}.md"
        path.parent.mkdir(exist_ok=True)
        head = "".join(f"{key}: {value}\n" for key, value in {"lang_tag": "en", "license": "cc0", **fields}.items())
        path.write_text(f"---\n{head}---\n\n{body}", encoding="utf-8")
        return path

    def edit(self, path, *changes):
        text = path.read_text(encoding="utf-8")
        for old, new in changes:
            self.assertIn(old, text)
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")

    def run_ok(self, kind, command, *arguments, env="away"):
        output, code = run(library.main, kind, command, *arguments, "--env", env)
        self.assertEqual(code, 0, output)
        return output

    def refuse(self, kind, command, *arguments, env="away"):
        output, code = run(library.main, kind, command, *arguments, "--env", env)
        self.assertNotEqual(code, 0, output)
        return f"{output}{code}"

    def flags(self, kind, env="away"):
        from webuddhist import envs, text

        notes = text.Library(envs.get(env), self.client(env), kind)
        [item] = text.assess_all(kind, [self.notes[kind]], notes)
        return item.flags

    def check_ok(self, *kinds, env="away"):
        for kind in kinds or self.notes:
            self.assertEqual(self.flags(kind, env), {"ok": ""}, kind)

    def client(self, env="away"):
        from webuddhist import envs

        return FakeLibrary.of(envs.get(env))

    def ids(self, kind, env="away"):
        name = "transliterations" if kind == "transliteration" else "texts"
        ledger = json.loads((VAULT / f"4-SYSTEM/ledgers/{env}/{name}.json").read_text())
        return ledger[self.notes[kind].relative_to(VAULT).as_posix()]

    def segment_ids(self, kind):
        return {s["reference"]: s["id"] for s in self.client().segments(self.ids(kind)["edition_id"])}

    def push_all(self, env="away"):
        for kind in self.notes:
            self.run_ok(kind, "push", "--yes", env=env)
        self.client(env).changes.clear()


class PushTest(NotesTest):
    def test_a_plan_changes_nothing(self):
        before = {path: path.read_bytes() for path in self.notes.values()}
        output = self.run_ok("text", "push")
        self.assertIn("POST /v2/texts/TEXT/editions  (4 segments)", output)
        self.assertIn("Planned: 1, failed: 0, not possible: 0. Add --yes to send the plan.", output)
        self.assertEqual(self.client().changes, [])
        self.assertEqual({path: path.read_bytes() for path in self.notes.values()}, before)
        self.assertFalse((VAULT / "4-SYSTEM/ledgers/away/texts.json").exists())

    def test_everything(self):
        self.push_all()
        self.check_ok()
        client, root = self.client(), self.ids("text")
        text = client.texts[root["text_id"]]
        self.assertEqual(text["title"], {"en": "Root"})
        self.assertEqual(text["category_ids"], ["c1"])
        self.assertEqual(text["contributions"], [{"type": "person", "role": "author", "bdrc": "P1"}])
        [toc] = client.get_annotations(root["edition_id"], "table-of-contents")
        self.assertEqual([s["span"] for s in toc["sections"]], [{"start": 0, "end": 109}, {"start": 109, "end": 282}])
        self.assertEqual(client.texts[self.ids("translation")["text_id"]]["translation_of"], root["text_id"])
        self.assertEqual(client.texts[self.ids("commentary")["text_id"]]["commentary_of"], root["text_id"])
        edition = client.editions[self.ids("transliteration")["edition_id"]]
        self.assertEqual((edition["text_id"], edition["phonetics_for"]), (root["text_id"], "fr"))
        pairs = client.pages(
            f"/v2/segmentations/s_{self.ids('commentary')['edition_id']}/alignments/s_{root['edition_id']}"
        )
        self.assertEqual(
            sorted((p["source_segment"]["reference"], p["target_segment"]["reference"]) for p in pairs),
            [("2", "1-1"), ("2", "1-2"), ("3", "2-1")],
        )

    def test_a_second_push_has_nothing_to_do(self):
        self.push_all()
        for kind in self.notes:
            self.assertIn("Planned: 0", self.run_ok(kind, "push"))

    def test_the_root_comes_first(self):
        for kind in ("translation", "commentary", "transliteration"):
            self.assertIn("root-not-on-env: Root isn't on away", self.run_ok(kind, "push", "--yes"))
        self.assertEqual(self.client().changes, [])

    def test_a_note_with_an_error(self):
        self.edit(self.root, ("license: cc0\n", ""))
        output = self.run_ok("text", "push", "--yes")
        self.assertIn("blocked: lint: license: required field missing", output)
        self.assertEqual(self.client().changes, [])

    def test_a_push_that_failed_halfway_goes_on(self):
        self.client().fail_at = "/editions"
        self.assertIn("FAILED: HTTP 503", self.refuse("text", "push", "--yes"))
        self.assertIn("edition-missing", self.flags("text"))
        self.client().fail_at = "yigchungs"
        self.refuse("text", "push", "--yes")
        self.assertEqual(self.flags("text").keys(), {"yigchungs-missing"})
        self.run_ok("text", "push", "--yes")
        self.check_ok("text")
        self.assertEqual(len(self.client().texts), 1)
        self.assertEqual(len(self.client().editions), 1)

    def test_only_some_parts(self):
        self.assertIn("so --only needs edition,text", self.run_ok("text", "push", "--only", "toc", "--yes"))
        self.run_ok("text", "push", "--only", "text,edition", "--yes")
        self.assertEqual(self.flags("text").keys(), {"toc-missing", "yigchungs-missing"})
        self.run_ok("text", "push", "--only", "toc", "--yes")
        self.assertEqual(self.flags("text").keys(), {"yigchungs-missing"})

    def test_lost_ids(self):
        self.push_all()
        (VAULT / "4-SYSTEM/ledgers/away/texts.json").unlink()
        self.assertIn("title-taken", self.flags("text"))
        self.assertIn("title-taken", self.run_ok("text", "push", "--yes"))
        self.assertEqual(self.client().changes, [])

    def test_a_title_among_many_similar_ones(self):
        for n in range(30):
            self.client().create_text({"title": {"en": f"Root {n}"}, "language": "en"})
        text = self.client().create_text({"title": {"en": "Root"}, "language": "en"})
        self.assertEqual(self.flags("text"), {"edition-missing": f"text {text['id']} has no edition"})

    def test_lost_ids_of_a_transliteration(self):
        self.push_all()
        ids = self.ids("transliteration")
        (VAULT / "4-SYSTEM/ledgers/away/transliterations.json").unlink()
        self.assertEqual(self.flags("transliteration").keys(), {"unrecorded"})
        self.run_ok("transliteration", "push", "--yes")
        self.assertEqual(self.ids("transliteration"), ids)
        self.assertEqual(self.client().changes, [])
        (VAULT / "4-SYSTEM/ledgers/away/transliterations.json").unlink()
        self.edit(self.phonetics, ("Recite", "Récitez"))
        self.assertEqual(self.flags("transliteration").keys(), {"twin"})

    def test_a_translation_without_transclusions_or_the_ids_of_the_root(self):
        self.run_ok("text", "push", "--yes")
        self.edit(self.translation, ("^2-2", "^2-3"))
        self.assertIn(
            "alignment-blocked: it has no transclusions of the root, and other block ids",
            self.run_ok("translation", "push", "--yes"),
        )
        self.run_ok("translation", "push", "--only", "text,edition", "--yes")
        self.assertIn("alignment-blocked", self.flags("translation"))

    def test_a_transclusion_of_a_block_that_the_root_does_not_have(self):
        self.run_ok("text", "push", "--yes")
        self.edit(self.commentary, ("#^2-1", "#^9-9"))
        self.assertIn("the root text has no ^9-9", self.run_ok("commentary", "push", "--yes"))

    def test_environments_do_not_mix(self):
        self.push_all()
        self.assertEqual(self.flags("text", "home"), {"new": ""})
        self.assertNotIn("edition_id", frontmatter.ids(self.root))
        self.push_all("home")
        self.check_ok(env="home")
        self.assertEqual(frontmatter.ids(self.root), self.ids("text", "home"))
        self.assertNotEqual(self.ids("text", "home"), self.ids("text"))


class UpdateTest(NotesTest):
    def setUp(self):
        super().setUp()
        self.push_all()

    def test_details(self):
        self.edit(self.root, ("license: cc0", "license: cc-by\ntags: [g1, g2]"), ("category_id: c1", "category_id: c3"))
        self.assertEqual(self.flags("text"), {"details-changed": "license, categories/c3, tags/g1, tags/g2"})
        self.run_ok("text", "update", "--yes")
        self.check_ok("text")
        text = self.client().texts[self.ids("text")["text_id"]]
        self.assertEqual((text["license"], text["tag_ids"]), ("cc-by", ["g1", "g2"]))

    def test_details_of_a_transliteration(self):
        self.edit(self.phonetics, ("phonetics_for: fr", "phonetics_for: es"))
        self.assertEqual(self.flags("transliteration"), {"details-changed": "phonetics_for"})
        self.run_ok("transliteration", "update", "--yes")
        self.check_ok("transliteration")

    def test_a_tag_that_the_note_does_not_have(self):
        text = self.client().texts[self.ids("text")["text_id"]]
        text["tag_ids"] = ["g1", "g9"]
        self.check_ok("text")
        self.edit(self.root, ("license: cc0", "license: cc0\ntags: [g1]"))
        self.assertEqual(self.flags("text"), {"tags-extra": "g9"})
        self.assertIn("Planned: 0", self.run_ok("text", "update"))
        self.assertIn("--confirm-remove", self.refuse("text", "delete", self.root, "--only", "tags", "--yes"))
        self.run_ok("text", "delete", self.root, "--only", "tags", "--yes", "--confirm-remove")
        self.assertEqual(text["tag_ids"], ["g1"])

    def test_a_corrected_word(self):
        before = self.segment_ids("text")
        self.edit(self.root, ("three times", "seven times"))
        self.assertEqual(self.flags("text"), {"segments-differ": "1 with another text"})
        self.run_ok("text", "update", "--yes")
        self.check_ok()
        self.assertEqual(self.segment_ids("text"), before)
        self.assertFalse((VAULT / "4-SYSTEM/reports/away/segment-id-maps/Root.json").exists())

    def test_a_split_keeps_ids_and_asks_for_nothing(self):
        before = self.segment_ids("text")
        self.edit(self.root, ("its causes,\n", "its causes, ^1-1a\n\n"))
        self.assertIn("^1-1: split, a part is ^1-1 now", self.run_ok("text", "update"))
        self.run_ok("text", "update", "--yes")
        self.check_ok("text")
        after = self.segment_ids("text")
        self.assertEqual(after["1-1a"], before["1-1"])
        self.assertEqual({r: after[r] for r in ("1-2", "2-1", "2-2")}, {r: before[r] for r in ("1-2", "2-1", "2-2")})

    def test_a_merge_writes_the_ids_that_are_gone(self):
        before = self.segment_ids("commentary")
        self.edit(
            self.commentary,
            ("It asks for happiness. ^2\n\n![[Root#^2-1]]\n\n", "![[Root#^2-1]]\n\nIt asks for happiness.\n"),
        )
        self.run_ok("commentary", "update", "--yes")
        self.check_ok("commentary")
        file = VAULT / "4-SYSTEM/reports/away/segment-id-maps/On joy.json"
        self.assertEqual(
            json.loads(file.read_text()),
            {
                "segment": [{"old_segment_id": before["3"], "new_segment_id": before["2"]}],
            },
        )

    def test_the_ids_of_several_updates(self):
        before = self.segment_ids("commentary")
        self.edit(
            self.commentary,
            ("It asks for happiness. ^2\n\n![[Root#^2-1]]\n\n", "![[Root#^2-1]]\n\nIt asks for happiness.\n"),
        )
        self.run_ok("commentary", "update", "--yes")
        self.edit(
            self.commentary,
            (
                "\n\n![[Root#^1-1]]\n\n![[Root#^1-2]]\n\n![[Root#^2-1]]\n\nIt asks for happiness.\n"
                "It ends with bliss. ^3\n",
                "\n",
            ),
        )
        self.run_ok("commentary", "update", "--only", "segments", "--yes", "--confirm-remove")
        file = VAULT / "4-SYSTEM/reports/away/segment-id-maps/On joy.json"
        self.assertEqual(
            json.loads(file.read_text()),
            {
                "segment": [
                    {"old_segment_id": before["3"], "new_segment_id": "deleted"},
                    {"old_segment_id": before["2"], "new_segment_id": "deleted"},
                ]
            },
        )

    def test_a_removed_segment_needs_a_yes_of_its_own(self):
        self.edit(self.root, ("<small>Recite three times.</small> ^1-2\n\n", ""))
        self.assertIn("^1-2: removed, 'Recite three times.'", self.run_ok("text", "update"))
        self.assertIn("--confirm-remove", self.refuse("text", "update", "--yes"))
        self.assertEqual(self.client().changes, [])
        self.run_ok("text", "update", "--yes", "--confirm-remove")
        self.assertEqual(list(self.segment_ids("text")), ["1-1", "2-1", "2-2"])

    def test_the_annotations_follow_the_segments(self):
        self.edit(self.root, ("# First ^1\n\n", "# First ^1\n\nHomage! ^1-0\n\n"))
        self.run_ok("text", "update", "--yes")
        self.check_ok("text")
        edition_id = self.ids("text")["edition_id"]
        self.assertEqual(
            [a["span"] for a in self.client().get_annotations(edition_id, "yigchungs")], [{"start": 97, "end": 116}]
        )

    def test_annotations_wait_for_the_segments(self):
        self.edit(self.root, ("# Second", "# Another"), ("May all", "May new"))
        output = self.run_ok("text", "update", "--only", "toc", "--yes")
        self.assertIn("update its segments first", output)
        self.assertEqual(self.client().changes, [])
        self.run_ok("text", "update", "--only", "segments,toc", "--yes")
        self.check_ok("text")

    def test_annotations(self):
        self.edit(self.root, ("# First", "# Beginning"), ("<small>Recite three times.</small>", "Recite three times."))
        self.assertEqual(self.flags("text").keys(), {"toc-differs", "yigchungs-extra"})
        old = self.ids("text")["toc_id"]
        self.run_ok("text", "update", "--yes")
        self.assertNotEqual(self.ids("text")["toc_id"], old)
        self.assertEqual(self.flags("text").keys(), {"yigchungs-extra"})
        self.run_ok("text", "delete", self.root, "--only", "yigchungs", "--yes")
        self.check_ok("text")

    def test_the_rest_of_the_annotations_stays(self):
        self.edit(
            self.root, ("I take refuge until enlightenment.", "<small>I take refuge until enlightenment.</small>")
        )
        self.run_ok("text", "update", "--yes")
        self.assertEqual(self.client().changes, [f"POST /v2/editions/{self.ids('text')['edition_id']}/yigchungs"])

    def test_alignment(self):
        self.edit(self.commentary, ("![[Root#^1-2]]\n\n", ""))
        self.assertEqual(self.flags("commentary"), {"alignment-differs": "0 pairs missing, 1 others on the library"})
        self.run_ok("commentary", "update", "--yes")
        self.check_ok("commentary")
        self.run_ok("commentary", "delete", self.commentary, "--only", "alignment", "--yes")
        self.assertEqual(self.flags("commentary").keys(), {"alignment-missing"})
        self.run_ok("commentary", "push", "--yes")
        self.check_ok("commentary")

    def test_an_alignment_from_the_root_is_turned_around(self):
        client = self.client()
        own, root = self.ids("translation")["edition_id"], self.ids("text")["edition_id"]
        client.alignments[root, own] = {(target, source) for source, target in client.alignments.pop((own, root))}
        self.assertEqual(self.flags("translation").keys(), {"alignment-reversed"})
        self.run_ok("translation", "update", "--yes")
        self.check_ok("translation")
        self.assertEqual(
            list(client.alignments), [(self.ids(k)["edition_id"], root) for k in ("commentary", "translation")]
        )

    def test_an_outdated_root(self):
        self.edit(self.root, ("^2-2", "^2-3"))
        self.edit(self.translation, ("^2-2", "^2-3"))
        self.edit(self.phonetics, ("^2-2", "^2-3"))
        self.assertIn("alignment-blocked", self.flags("translation"))
        self.assertEqual(self.flags("transliteration").keys(), {"root-outdated"})
        for kind in self.notes:
            self.run_ok(kind, "update", "--yes")
        self.check_ok("text", "translation", "commentary")

    def test_gone(self):
        self.client().texts.clear()
        self.assertEqual(self.flags("text").keys(), {"gone"})
        self.assertIn("gone: text", self.run_ok("text", "push", "--yes"))
        self.assertEqual(self.client().changes, [])

    def test_another_root(self):
        self.client().texts[self.ids("translation")["text_id"]]["translation_of"] = "t99"
        self.assertEqual(self.flags("translation").keys(), {"link-differs"})

    def test_an_id_in_the_frontmatter_that_was_replaced(self):
        self.push_all("home")
        client, ids = self.client("home"), self.ids("text", "home")
        [toc] = client.get_annotations(ids["edition_id"], "table-of-contents")
        client.delete_annotation("table-of-contents", toc["id"])
        new = client.create_annotations(ids["edition_id"], "table-of-contents", {"sections": toc["sections"]})["id"]
        self.assertEqual(self.flags("text", "home").keys(), {"ids-stale"})
        self.run_ok("text", "update", "--yes", env="home")
        self.assertEqual(frontmatter.ids(self.root)["toc_id"], new)
        self.check_ok("text", env="home")

    def test_ids_that_contradict_each_other(self):
        self.push_all("home")
        self.edit(self.root, (self.ids("text", "home")["edition_id"], self.ids("translation", "home")["edition_id"]))
        self.assertEqual(self.flags("text", "home").keys(), {"ids-differ"})

    def test_a_failure_doesnt_stop_the_other_notes(self):
        second = self.write("Text/Another", ROOT, title="Another", file_type="root-text")
        self.run_ok("text", "push", "--yes")
        for path in (self.root, second):
            self.edit(path, ("three times", "seven times"))
        self.client().fail_at = "PATCH"
        self.assertIn("Sent: 1, failed: 1", self.refuse("text", "update", "--yes"))
        self.assertIn("Sent: 1, failed: 0", self.run_ok("text", "update", "--yes"))


class CommandTest(NotesTest):
    def test_a_protected_environment(self):
        self.assertIn("POST /v2/texts", self.run_ok("text", "push", env="guarded"))
        for confirmed in ([], ["--confirm", "away"]):
            self.assertIn("--confirm guarded", self.refuse("text", "push", "--yes", *confirmed, env="guarded"))
        self.assertEqual(self.client("guarded").changes, [])
        self.run_ok("text", "push", "--yes", "--confirm", "guarded", env="guarded")
        self.check_ok("text", env="guarded")

    def test_what_makes_no_sense(self):
        for command in (
            ["text", "push", "--only", "alignment"],
            ["transliteration", "push", "--only", "toc"],
            ["text", "replace"],
            ["text", "delete", "--only", "toc"],
            ["text", "delete", self.root],
        ):
            self.refuse(*command)
        self.assertEqual(self.client().changes, [])

    def test_only_notes_of_the_kind(self):
        folder = VAULT / "1-SOURCES"
        for kind, name in (
            ("text", "Root"),
            ("translation", "Joy"),
            ("commentary", "On joy"),
            ("transliteration", "Joy"),
        ):
            output = self.run_ok(kind, "status", folder)
            self.assertIn("Notes on away: 1", output)
            self.assertIn(f"\n{name}\n", output)

    def test_a_report(self):
        self.run_ok("text", "push", "--yes", "--report")
        report = (VAULT / "4-SYSTEM/reports/away/text-push.md").read_text()
        self.assertIn("# Text push on away", report)
        self.assertIn("## Changes\n\n- [[1-SOURCES/Text/Root|Root]]\n  - POST /v2/texts\n", report)
        self.assertIn("## State\n\n- [[1-SOURCES/Text/Root|Root]]: ok", report)

    def test_an_error_while_reading(self):
        self.push_all()
        self.client().fail_at = "GET"
        with self.assertRaises(ApiError):
            run(library.main, "text", "status", "--env", "away")


if __name__ == "__main__":
    unittest.main()
