import contextlib
import io
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from support import REPOSITORY

try:
    import requests  # noqa: F401
except ImportError:
    raise unittest.SkipTest("the glossary skill needs requests")

PAGES = {
    "/v2/editions/e1/segments": [
        {"id": "x1", "text_lines": ["First line", "second line"]},
        {"id": "x2", "text_lines": ["Third line"]},
        {"id": "x3", "text_lines": ["Fourth line"]},
    ],
    "/v2/segments/x1/related": [
        {"relation": "translation", "text_lines": ["Erste Zeile", "zweite Zeile"]},
        {"relation": "commentary", "text_lines": ["It begins."]},
        {"relation": None, "text_lines": ["Something else"]},
        {"relation": "root", "text_lines": ["The root"]},
        {"relation": "translation", "text_lines": ["Première ligne"]},
    ],
    "/v2/segments/x3/related": [],
}


class GlossaryTest(unittest.TestCase):
    """The language models and the writer of the notes aren't a part of these tests."""

    def setUp(self):
        self.prompts, self.requests = [], []

        def generate(**arguments):
            self.prompts.append((arguments["input_text"], arguments["commentaries"], arguments["translations"]))
            return "", {}

        modules = {
            "gloss": SimpleNamespace(generate_gloss=lambda **_: ("", {})),
            "model": SimpleNamespace(get_model_router=lambda: SimpleNamespace(get_model=lambda name: name)),
            "obsidian_export": SimpleNamespace(
                write_obsidian_gloss_ucca_direct=lambda **arguments: {"gloss": [arguments["file_stem"]]}
            ),
            "ucca_generator": SimpleNamespace(generate_ucca_graph=generate),
        }
        scripts = str(REPOSITORY / "glossary_extraction" / "scripts")
        for patch in (
            mock.patch.dict(sys.modules, modules),
            mock.patch.object(sys, "path", [scripts, *sys.path]),
            mock.patch.dict(os.environ, {"DEV_API_KEY": "of dev"}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("PROD_API_KEY", None)
        sys.modules.pop("library", None)
        sys.modules.pop("run_glossary_to_obsidian", None)
        import run_glossary_to_obsidian

        self.skill = run_glossary_to_obsidian
        patched = mock.patch("requests.Session.get", lambda session, url, **options: self.get(session, url, **options))
        patched.start()
        self.addCleanup(patched.stop)

    def get(self, session, url, params, timeout):
        """Pages of two, whatever the limit is."""
        host, path = url.split("/api")
        self.requests.append((host, session.headers["X-API-Key"]))
        items, start = PAGES[path], params["offset"]
        page = {"items": items[start : start + 2], "has_more": len(items) > start + 2}
        return SimpleNamespace(json=lambda: page, raise_for_status=lambda: None)

    def run_skill(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.skill.main(["--edition-id", "e1", "--env", "dev", *arguments])
        return json.loads(output.getvalue())

    def test_dry_run(self):
        self.assertEqual(self.run_skill("--dry-run"), {"segments": [[0, "x1"], [1, "x1"], [2, "x2"], [3, "x3"]]})
        self.assertEqual(self.run_skill("--dry-run", "--indices", "1,3"), {"segments": [[1, "x1"], [3, "x3"]]})
        self.assertEqual(self.prompts, [])
        self.assertEqual(set(self.requests), {("https://dev.library.webuddhist.com", "of dev")})

    def test_each_line_with_the_commentaries_and_translations_of_its_segment(self):
        written = self.run_skill("--indices", "1,3")
        self.assertEqual(
            self.prompts,
            [
                ("second line", ["It begins."], ["Erste Zeile\nzweite Zeile", "Première ligne"]),
                ("Fourth line", [], []),
            ],
        )
        self.assertEqual(
            written,
            [
                {"segment_index": 1, "segment_id": "x1", "written": {"gloss": ["x1-full"]}},
                {"segment_index": 3, "segment_id": "x3", "written": {"gloss": ["x3-full"]}},
            ],
        )

    def test_every_environment_has_its_own_key(self):
        with self.assertRaisesRegex(SystemExit, "PROD_API_KEY"):
            self.skill.main(["--edition-id", "e1"])


if __name__ == "__main__":
    unittest.main()
