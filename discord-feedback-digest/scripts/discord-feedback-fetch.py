"""Read-only Discord collection for run_feedback.py."""
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

API = "https://discord.com/api/v10"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".tiff"}


def die(msg: str, code: int = 1):
    raise RuntimeError("Collection or model call incomplete")


def get_token() -> str:
    tok = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not tok:
        die("DISCORD_BOT_TOKEN is not set. See SETUP.md (store it in ~/.zshrc).")
    return tok


def get_guild_id(channel_id: str, token: str) -> str:
    """Look up the channel's guild so we can build working jump-to-message URLs.
    (The messages endpoint doesn't return guild_id.)"""
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": "WeBuddhistFeedbackBot (https://webuddhist.com, 1.0)",
    }
    try:
        r = requests.get(f"{API}/channels/{channel_id}", headers=headers, timeout=30)
        if r.status_code == 200:
            return r.json().get("guild_id") or "@me"
    except Exception:  # noqa: BLE001
        pass
    return "@me"


def fetch_messages(channel_id: str, token: str, after_dt: datetime, max_pages: int = 20):
    """Page backwards through channel history, keeping messages newer than after_dt."""
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": "WeBuddhistFeedbackBot (https://webuddhist.com, 1.0)",
    }
    collected = []
    before = None
    for _ in range(max_pages):
        params = {"limit": 100}
        if before:
            params["before"] = before
        r = requests.get(
            f"{API}/channels/{channel_id}/messages",
            headers=headers, params=params, timeout=30,
        )
        if r.status_code == 401:
            die("401 Unauthorized — bad token. Check DISCORD_BOT_TOKEN.")
        if r.status_code == 403:
            die("403 Forbidden — the bot lacks View Channel / Read Message "
                "History in this channel, or isn't in the server. See SETUP.md.")
        if r.status_code == 429:
            retry = float(r.headers.get("Retry-After", "2"))
            print(f"Rate limited; sleeping {retry}s", file=sys.stderr)
            time.sleep(retry)
            continue
        if r.status_code != 200:
            die(f"Discord API {r.status_code}: {r.text[:300]}")

        batch = r.json()
        if not batch:
            break

        stop = False
        for m in batch:
            ts = datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00"))
            if ts < after_dt:
                stop = True
                break
            collected.append(m)
        before = batch[-1]["id"]
        if stop or len(batch) < 100:
            break
        time.sleep(0.3)  # be polite to the rate limiter
    else:
        die("Incomplete history")
    return collected


def fetch_after(channel_id: str, token: str, after_id: str, max_pages: int = 50):
    """Page forward through history, returning every message newer than after_id."""
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": "WeBuddhistFeedbackBot (https://webuddhist.com, 1.0)",
    }
    collected = []
    seen = set()
    after = after_id
    for _ in range(max_pages):
        params = {"limit": 100, "after": after}
        r = requests.get(
            f"{API}/channels/{channel_id}/messages",
            headers=headers, params=params, timeout=30,
        )
        if r.status_code == 401:
            die("401 Unauthorized — bad token. Check DISCORD_BOT_TOKEN.")
        if r.status_code == 403:
            die("403 Forbidden — the bot lacks View Channel / Read Message "
                "History in this channel, or isn't in the server. See SETUP.md.")
        if r.status_code == 429:
            retry = float(r.headers.get("Retry-After", "2"))
            print(f"Rate limited; sleeping {retry}s", file=sys.stderr)
            time.sleep(retry)
            continue
        if r.status_code != 200:
            die(f"Discord API {r.status_code}: {r.text[:300]}")

        batch = r.json()  # NOTE: Discord returns newest-first even when using `after`
        if not batch:
            break
        new = list({m["id"]: m for m in batch if m["id"] not in seen}.values())
        if not new:
            break  # safety: nothing new came back, stop instead of looping
        for m in new:
            seen.add(m["id"])
        collected.extend(new)
        after = max(batch, key=lambda m: int(m["id"]))["id"]  # highest ID seen
        if len(batch) < 100:
            break
        time.sleep(0.3)
    else:
        die("Incomplete incremental page sequence")
    # Return newest-first, matching fetch_messages (download_images reverses it).
    collected.sort(key=lambda m: int(m["id"]), reverse=True)
    return collected


def downscale_image(path: Path, max_edge: int):
    """Shrink an image in place so its longest side <= max_edge px. Vision models
    bill images by size, so this directly cuts vision-token cost. No-op if
    max_edge<=0, Pillow is missing, or the image is already small enough."""
    if max_edge <= 0:
        return
    try:
        from PIL import Image  # optional dep; skip silently if not installed
    except Exception:  # noqa: BLE001
        return
    try:
        with Image.open(path) as im:
            w, h = im.size
            if max(w, h) <= max_edge:
                return
            scale = max_edge / float(max(w, h))
            resized = im.resize((max(1, round(w * scale)), max(1, round(h * scale))))
            if path.suffix.lower() in (".jpg", ".jpeg"):
                resized.convert("RGB").save(path, "JPEG", quality=85, optimize=True)
            else:
                resized.save(path)
    except OSError:
        raise ValueError("Invalid image") from None


def download_images(messages, channel_id: str, img_dir: Path, guild_id: str = "@me",
                    max_edge: int = 1280):
    img_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for m in reversed(messages):  # oldest first, reads more naturally
        author = m.get("author", {}).get("global_name") \
            or m.get("author", {}).get("username", "unknown")
        ts = m["timestamp"]
        guild_hint = m.get("guild_id") or guild_id
        jump = f"https://discord.com/channels/{guild_hint}/{channel_id}/{m['id']}"
        image_paths = []
        for number, att in enumerate(m.get("attachments", [])):
            url = att.get("url", "")
            ext = Path(urlparse(url).path).suffix.lower()
            ctype = (att.get("content_type") or "").lower()
            if ext in IMAGE_EXTS or ctype.startswith("image/"):
                safe = f"{m['id']}_{number}{ext}"
                dest = img_dir / safe
                last_err = None
                for attempt in range(3):  # transient CDN 5xx/timeouts usually clear on retry
                    try:
                        resp = requests.get(url, timeout=60)
                        resp.raise_for_status()
                        dest.write_bytes(resp.content)
                        downscale_image(dest, max_edge)
                        image_paths.append(str(dest))
                        last_err = None
                        break
                    except Exception as e:  # noqa: BLE001
                        last_err = e
                        if attempt < 2:
                            time.sleep(2 * (attempt + 1))  # 2s, then 4s
                if last_err is not None:
                    raise RuntimeError("Incomplete screenshot fetch")
        records.append({
            "id": m["id"],
            "author": author,
            "timestamp": ts,
            "content": m.get("content", ""),
            "jump_url": jump,
            "images": image_paths,
        })
    return records
