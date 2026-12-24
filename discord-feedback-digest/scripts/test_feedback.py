import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from PIL import Image, ImageDraw

import feedback_drive as fd
import run_feedback as run


def example(folder):
    path = Path(folder) / "synthetic.png"
    image = Image.new("RGB", (520, 160), "#123535")
    draw = ImageDraw.Draw(image)
    draw.text((25, 26), "SYNTHETIC   /   OFFLINE PRACTICE", fill="white", font_size=19)
    draw.text((25, 78), "Audio unavailable offline", fill="#ffdf92", font_size=31)
    image.save(path)
    channel = fd.CHANNELS[0]
    mid = "100000000000000001"
    row = dict(channel=channel, id=mid, images=[str(path)], timestamp="2026-12-20T10:00:00Z",
               jump_url=f"https://discord.com/channels/100000000000000000/{channel}/{mid}",
               content="This?", author="Fixture")
    item = dict(messages=["m1"], audience="mother", priority="P1", section="dev",
                feature="Offline practice", title="Synthetic test • audio unavailable",
                detail="The test screen shows an error when opening audio offline.",
                type="user report", claim="The example listener could not start practice.",
                confidence="medium", reason="One simulated report with a matching screenshot.",
                scope="Synthetic example only", language="English", persona="unknown",
                job="Practice without a network", independent_sources="unknown",
                contradictions="unknown", route="reality")
    return row, dict(items=[item], non_feedback=[])


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.stage = Path(temp.name)
        self.row, self.reply = example(self.stage)

    def test_render(self):
        items = fd.records([self.row], self.reply)
        buf, shots = fd.render(items * 2, {})
        with ZipFile(buf) as z:
            self.assertEqual(len([n for n in z.namelist() if n.startswith("word/media/")]), 1)
            self.assertIn(self.row["jump_url"].encode(), z.read("word/_rels/document.xml.rels"))
            self.assertIn(b"One simulated report", z.read("word/document.xml"))
        self.assertFalse(fd.render(items, {shots[0]: "old"})[1])

    def test_selective_vision(self):
        import json
        with patch.object(run.digest, "call_kimi", return_value=json.dumps(self.reply)) as model:
            for content, expected in [("This?", True), ("I cannot begin my evening practice offline " * 8, False)]:
                run.classify([dict(self.row, content=content)], self.stage)
                self.assertEqual(any(x["type"] == "image_url" for x in model.call_args.args[0]), expected)

    def test_failed_publish_replay(self):
        drive, done = Mock(), set()
        drive.publish.side_effect = [RuntimeError(), None]
        def replay():
            run.process([self.row] * 2, drive, self.stage, done, {}, True,
                        lambda rows, _: fd.records(rows, self.reply))
        self.assertRaises(RuntimeError, replay)
        self.assertFalse(done)
        replay()
        replay()
        self.assertEqual(drive.publish.call_count, 2)
        self.assertEqual(len(done), 1)

    def test_isolation(self):
        for audience in ("partner", "unknown"):
            self.reply["items"][0]["audience"] = audience
            self.assertRaises(ValueError, fd.records, [self.row], self.reply)
        self.assertRaises(ValueError, fd.source, dict(self.row, channel="123"))
        self.assertRaises(ValueError, fd.check_acl, [{"type": "anyone"}], {"pair"})
        self.assertRaises(ValueError, fd.check_acl, [{"type": "user", "emailAddress": "other"}], {"pair"})

    def test_routes_and_omissions(self):
        for route, label in fd.ROUTES.items():
            self.reply["items"][0]["route"] = route
            buf, _ = fd.render(fd.records([self.row], self.reply), {})
            self.assertIn(label.encode(), ZipFile(buf).read("word/document.xml"))
            self.assertIn(fd.REVIEW_DOCS[route].encode(), ZipFile(buf).read("word/_rels/document.xml.rels"))
        self.assertRaises(ValueError, fd.records, [self.row], dict(items=[], non_feedback=[]))

    @patch.object(Path, "read_text", return_value=__import__("json").dumps(
        {c: {"last_message_id": "123"} for c in fd.CHANNELS}))
    def test_verified_cursors_only(self, _seed):
        d = fd.Drive.__new__(fd.Drive)
        d.files, d.verify = Mock(), Mock()
        channel = fd.CHANNELS[0]
        mid = "1999999999999999999"
        props = dict(wb="discord-v1", msg0="discord:"+channel+":"+mid)
        d.files.list.return_value.execute.return_value = dict(files=[dict(id="x", mimeType=fd.DOC, properties=props)])
        d.inventory()
        self.assertLess(d.watermarks[channel], int(mid))
        props["cursor"] = channel+":"+mid
        d.verify.side_effect = ValueError()
        self.assertRaises(ValueError, d.inventory)
        self.assertLess(d.watermarks[channel], int(mid))
        d.verify.side_effect = None
        d.inventory()
        self.assertEqual(d.watermarks[channel], int(mid))

    def test_pilot_replay(self):
        d = fd.Drive.__new__(fd.Drive)
        d.files, d.verify, d.check_folder, d.publish = Mock(), Mock(), Mock(), Mock()
        d.files.list.return_value.execute.side_effect = [
            {"files": []}, {"files": [{"id": "existing", "properties": {"images": "1"}}]}]
        for _ in range(2):
            d.pilot(self.row, fd.records([self.row], self.reply))
        d.publish.assert_called_once()
        d.verify.assert_called_once_with("existing", {"images": "1"})

    def test_prompt_and_fetch(self):
        self.assertIn("non_feedback", run.digest.system_prompt())
        with patch.object(run.fetch.requests, "get") as get:
            get.return_value.status_code = 200
            get.return_value.json.return_value = [{"id": "101"}, {"id": "100"}, {"id": "100"}]
            self.assertEqual(len(run.fetch.fetch_after(fd.CHANNELS[0], "fixture", "99")), 2)

    def test_missing_image(self):
        d = fd.Drive.__new__(fd.Drive)
        d.docs, d.check_permissions = Mock(), Mock()
        d.docs.get.return_value.execute.return_value = {"body": {"content": []}}
        self.assertRaises(ValueError, d.verify, "x", {"images": "1"})


if __name__ == "__main__":
    if sys.argv[1:] == ["--pilot"]:
        with tempfile.TemporaryDirectory() as folder:
            row, reply = example(folder)
            fd.Drive().pilot(row, fd.records([row], reply))
            print("Synthetic Drive pilot verified")
    else:
        unittest.main()
