"""Read-only preflight. Output aggregate counts only. Never infer missing channel IDs."""
from collections import Counter
import hashlib
from pathlib import Path
import re


def inventory(root):
    counts = Counter()
    images = set()
    ids = set()
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name in ("Digest.md", "Thread.md"):
            counts[path.name] += 1
            text = path.read_text(encoding="utf-8")
            if "discord.com/channels/" not in text:
                counts["documents without source links"] += 1
        elif path.suffix.lower() in {".jpg", ".png", ".jpeg", ".webp", ".gif"}:
            counts["screenshots"] += 1
            data = path.read_bytes()
            if data.startswith(b"version https://git-lfs.github.com/spec"):
                counts["unresolved LFS pointers"] += 1
                continue
            images.add(hashlib.sha256(data).digest())
            match = re.match(r"(\d{17,20})_", path.name)
            if match:
                ids.add(match[1])
            else:
                counts["screenshots without ID"] += 1
    counts["distinct screenshot bytes"] = len(images)
    counts["candidate message IDs"] = len(ids)
    return dict(counts)


if __name__ == "__main__":
    root = Path("20_PRODUCTS/26_Webuddhist/Feedback")
    if not root.is_dir():
        raise SystemExit("Run from a host checkout containing historical feedback")
    print(inventory(root))
