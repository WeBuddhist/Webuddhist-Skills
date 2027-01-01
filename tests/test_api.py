import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import product
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from webuddhist.api import ApiError, Client
from webuddhist.envs import Env


class Handler(BaseHTTPRequestHandler):
    """Gives the next of the prepared answers, and keeps the requests."""

    answers: list = []
    requests: list = []

    def answer(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.requests.append((self.command, self.path, dict(self.headers), body))
        status, headers, data = self.answers.pop(0)
        if status is None:
            self.connection.close()
            return
        content = b"" if data is None else json.dumps(data).encode()
        self.send_response(status)
        for name, value in {"Content-Length": len(content), **headers}.items():
            self.send_header(name, str(value))
        self.end_headers()
        self.wfile.write(content)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

    def log_message(self, *_):
        pass


DROPPED = (None, {}, None)
CUT_OFF = (200, {"Content-Length": 1000}, "done")


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("localhost", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.answers, Handler.requests = [], []
        self.sleep = self.enterContext(mock.patch("time.sleep"))
        self.enterContext(mock.patch.dict(os.environ, {"TEST_API_KEY": "the key", "NO_PROXY": "localhost"}))
        self.client = Client(Env("test", f"http://localhost:{self.server.server_port}"))

    def enterContext(self, context):
        result = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return result

    def test_a_request(self):
        Handler.answers = [(201, {}, {"id": "t1"})]
        self.assertEqual(self.client.call("POST", "/v2/texts", {"title": {"bo": "བདེ་བ"}}), {"id": "t1"})
        [(method, path, headers, body)] = Handler.requests
        self.assertEqual((method, path, json.loads(body)), ("POST", "/v2/texts", {"title": {"bo": "བདེ་བ"}}))
        self.assertEqual(headers["X-Api-Key"], "the key")
        self.assertEqual(headers["X-Application"], "webuddhist")
        self.assertEqual(headers["Content-Type"], "application/json")

    def test_an_answer_without_content(self):
        Handler.answers = [(204, {}, None)]
        self.assertIsNone(self.client.call("DELETE", "/v2/texts/t1/tags/a"))

    def test_a_query(self):
        Handler.answers = [(200, {}, [])]
        self.client.get("/v2/texts", title="བདེ་བ་ & more", language="bo")
        self.assertEqual(
            Handler.requests[0][1],
            "/v2/texts?title=%E0%BD%96%E0%BD%91%E0%BD%BA%E0%BC%8B%E0%BD%96%E0%BC%8B+%26+more&language=bo",
        )

    def test_an_error_has_the_answer_and_not_the_key(self):
        Handler.answers = [(422, {}, {"detail": "no such language"})]
        with self.assertRaises(ApiError) as raised:
            self.client.call("POST", "/v2/texts", {})
        self.assertEqual(raised.exception.status, 422)
        self.assertIn('HTTP 422 from POST /v2/texts on test: {"detail": "no such language"}', str(raised.exception))
        self.assertNotIn("the key", str(raised.exception))
        self.assertEqual(len(Handler.requests), 1)

    def test_find(self):
        Handler.answers = [(200, {}, {"id": "t1"}), (404, {}, {}), (500, {}, {})]
        self.assertEqual(self.client.find("/v2/texts/t1"), {"id": "t1"})
        self.assertIsNone(self.client.find("/v2/texts/t2"))
        with self.assertRaises(ApiError):
            self.client.find("/v2/texts/t3")

    def test_pages(self):
        Handler.answers = [(200, {}, {"items": [1, 2], "has_more": True}), (200, {}, {"items": [3], "has_more": False})]
        self.assertEqual(self.client.pages("/v2/things", kind="a"), [1, 2, 3])
        self.assertEqual(
            [path for _, path, *_ in Handler.requests], ["/v2/things?kind=a&offset=0", "/v2/things?kind=a&offset=2"]
        )

    def test_an_edition_without_segmentation_has_no_segments(self):
        Handler.answers = [(404, {}, {}), (503, {}, {})]
        self.assertEqual(self.client.segments("e1"), [])
        with self.assertRaises(ApiError):
            self.client.segments("e1")

    def test_the_default_segmentation(self):
        listed = [{"id": "s1", "is_default": True}, {"id": "s2", "is_default": False}]
        Handler.answers = [(200, {}, listed), (200, {}, listed[1:]), (200, {}, [])]
        self.assertEqual([self.client.segmentation_id("e1") for _ in range(3)], ["s1", None, None])

    def test_every_request_waits_while_a_release_is_installed(self):
        for method in ("GET", "POST"):
            Handler.answers = [(503, {"Retry-After": "7"}, {}), (200, {}, "done")]
            self.assertEqual(self.client.call(method, "/v2/texts", b"{}"), "done")
            self.sleep.assert_called_with(7)

    def test_it_waits_only_twice(self):
        Handler.answers = [(503, {"Retry-After": "7"}, {})] * 3
        with self.assertRaises(ApiError) as raised:
            self.client.get("/v2/texts")
        self.assertEqual(raised.exception.status, 503)
        self.assertEqual(self.sleep.call_count, 2)

    def test_reading_survives_a_dropped_connection(self):
        Handler.answers = [DROPPED, CUT_OFF, (200, {}, "done")]
        self.assertEqual(self.client.get("/v2/texts"), "done")

    def test_a_change_is_never_repeated_after_a_dropped_connection(self):
        for method, answer in product(("POST", "PUT", "PATCH", "DELETE"), (DROPPED, CUT_OFF)):
            with self.subTest(method, answer=answer):
                Handler.answers, Handler.requests = [answer, (200, {}, "done")], []
                with self.assertRaises(ApiError) as raised:
                    self.client.call(method, "/v2/texts", {})
                self.assertIsNone(raised.exception.status)
                self.assertEqual(len(Handler.requests), 1)

    def test_upload(self):
        Handler.answers = [(201, {}, {"id": "r1"})]
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / 'a "name".MP3'
            file.write_bytes(b"\x00\r\nsound")
            self.client.upload("/v2/audios/u1/recordings", {"edition_id": "e1"}, file, "audio/mpeg")
        [(_, _, headers, body)] = Handler.requests
        boundary = headers["Content-Type"].removeprefix("multipart/form-data; boundary=").encode()
        metadata, sound = body.split(b"--" + boundary)[1:3]
        self.assertIn(b'name="metadata"\r\n\r\n{"edition_id": "e1"}\r\n', metadata)
        self.assertIn(
            b'name="file"; filename="recording.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n\x00\r\nsound\r\n', sound
        )
        self.assertTrue(body.endswith(b"--" + boundary + b"--\r\n"))


if __name__ == "__main__":
    unittest.main()
