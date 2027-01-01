"""A small HTTP client for one library environment, with only the standard library."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from http.client import HTTPException
from itertools import count
from pathlib import Path
from urllib.parse import urlencode

MAX_TRIES = 3


class ApiError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, env):
        self.env = env
        self.headers = env.headers()

    def call(self, method, path, body=None, content_type="application/json", timeout=300):
        """Send a request and return the JSON of the response.

        A GET is repeated when the connection drops. A change is repeated only when the library answers that it
        didn't make it: while a new release is installed, it asks to try again later.
        """
        data = body if body is None or isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        headers = {**self.headers, "Content-Type": content_type}
        request = urllib.request.Request(self.env.url + path, data, headers, method=method)
        for attempt in count(1):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.loads(response.read() or "null")
            except urllib.error.HTTPError as error:
                wait = error.headers.get("Retry-After")
                if wait is None or attempt == MAX_TRIES:
                    detail = error.read().decode(errors="replace")[:600]
                    message = f"HTTP {error.code} from {method} {path} on {self.env.name}: {detail}"
                    raise ApiError(message, error.code) from None
            except (OSError, HTTPException) as error:
                if method != "GET" or attempt == MAX_TRIES:
                    raise ApiError(f"no answer to {method} {path} from {self.env.name}: {error}") from None
                wait = 3 * attempt
            time.sleep(int(wait))

    def get(self, path, **query):
        return self.call("GET", f"{path}?{urlencode(query, doseq=True)}" if query else path)

    def find(self, path):
        """The resource, or None when it doesn't exist."""
        try:
            return self.get(path)
        except ApiError as error:
            if error.status == 404:
                return None
            raise

    def pages(self, path, **query):
        """The items of all pages."""
        items, has_more = [], True
        while has_more:
            page = self.get(path, **query, offset=len(items))
            items += page["items"]
            has_more = page["has_more"]
        return items

    def segments(self, edition_id):
        """The segments of the default segmentation with their text, or none when the edition has no segmentation."""
        try:
            return self.pages(f"/v2/editions/{edition_id}/segments")
        except ApiError as error:
            if error.status == 404:
                return []
            raise

    def segmentation_id(self, edition_id):
        """The default segmentation, which the library lists first."""
        listed = self.get(f"/v2/editions/{edition_id}/segmentations")
        return listed[0]["id"] if listed and listed[0]["is_default"] else None

    def upload(self, path, metadata: dict, file: Path, content_type: str):
        """Send a file together with its metadata."""
        boundary = uuid.uuid4().hex
        body = b"\r\n".join([
            f"--{boundary}".encode(),
            b'Content-Disposition: form-data; name="metadata"',
            b"",
            json.dumps(metadata, ensure_ascii=False).encode(),
            f"--{boundary}".encode(),
            f'Content-Disposition: form-data; name="file"; filename="recording{file.suffix.lower()}"'.encode(),
            f"Content-Type: {content_type}".encode(),
            b"",
            file.read_bytes(),
            f"--{boundary}--".encode(),
            b"",
        ])
        return self.call("POST", path, body, f"multipart/form-data; boundary={boundary}", timeout=1800)
