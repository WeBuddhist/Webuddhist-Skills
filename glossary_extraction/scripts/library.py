"""Read segments from the WeBuddhist library.

The API is documented at https://library.webuddhist.com/api/llms.txt. Read it before you change this file.
"""

import os

import requests

URLS = {
    "dev": "https://dev.library.webuddhist.com/api",
    "testing": "https://testing.library.webuddhist.com/api",
    "prod": "https://library.webuddhist.com/api",
}


class Library:
    def __init__(self, env):
        key_name = f"{env.upper()}_API_KEY"
        if not os.environ.get(key_name):
            raise SystemExit(f"Set {key_name} to your API key for the {env} library.")
        self.url = URLS[env]
        self.session = requests.Session()
        self.session.headers["X-API-Key"] = os.environ[key_name]

    def _pages(self, path, limit):
        """The items of all pages."""
        items, has_more = [], True
        while has_more:
            response = self.session.get(self.url + path, params={"offset": len(items), "limit": limit}, timeout=60)
            response.raise_for_status()
            page = response.json()
            items += page["items"]
            has_more = page["has_more"]
        return items

    def lines(self, edition_id):
        """The segment id and the text of each line of an edition."""
        segments = self._pages(f"/v2/editions/{edition_id}/segments", limit=500)
        return [(segment["id"], line) for segment in segments for line in segment["text_lines"]]

    def context(self, segment_id):
        """The commentaries and the translations of a segment."""
        texts = {"commentary": [], "translation": []}
        for segment in self._pages(f"/v2/segments/{segment_id}/related", limit=100):
            if segment["relation"] in texts:
                texts[segment["relation"]].append("\n".join(segment["text_lines"]))
        return texts["commentary"], texts["translation"]
