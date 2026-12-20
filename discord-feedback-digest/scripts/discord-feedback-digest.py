"""Selective vision and triage for run_feedback.py."""
import base64
import io
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parent.parent
PROMPT_FILE = REPO / "80_SYSTEM/82_Skills/UX/discord-feedback-digest/digest-prompt.md"

if (REPO / "digest-prompt.md").is_file():
    PROMPT_FILE = REPO / "digest-prompt.md"

STITCH_GAP_SECONDS = 10 * 60   # same author within 10 min = one feedback unit
VISION_MAX_EDGE = 768          # downscale for the request only; staged copy is untouched
VAGUE_WORDS = re.compile(
    r"\b(this|these|that|here|there|see|look|above|below|attached|screenshot|"
    r"like so|wrong|weird|strange|broken|issue|bug|error|why|what)\b|\?",
    re.IGNORECASE,
)


def die(msg: str, code: int = 1):
    raise RuntimeError("Collection or model call incomplete")


# ---------- input ----------

def clean_text(s: str) -> str:
    """Discord markup → readable text (mentions, channels, custom emoji)."""
    s = re.sub(r"<@!?&?\d+>", "@someone", s)
    s = re.sub(r"<#\d+>", "#channel", s)
    s = re.sub(r"<a?:(\w+):\d+>", r":\1:", s)
    return s.strip()


def load_messages(stage: Path):
    path = stage / "messages.json"
    if not path.exists():
        die(f"{path} not found — run discord-feedback-fetch.py first.")
    raw = json.loads(path.read_text())
    msgs, images = [], {}
    for n, r in enumerate(raw, 1):
        img_ids = []
        for p in r.get("images", []):
            src = Path(p)
            if not src.exists():                       # absolute paths from another machine
                src = stage / "images" / src.name
            if not src.exists():
                raise ValueError("Missing screenshot")
            iid = f"i{len(images) + 1}"
            images[iid] = {"src": src, "name": src.name, "msg": f"m{n}"}
            img_ids.append(iid)
        msgs.append({
            "id": f"m{n}",
            "author": r.get("author") or "unknown",
            "ts": datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")),
            "text": clean_text(r.get("content", "")),
            "images": img_ids,
        })
    return msgs, images


def stitch(msgs):
    """Group consecutive same-author messages sent close together."""
    units = []
    for m in msgs:
        last = units[-1] if units else None
        if (last and last[-1]["author"] == m["author"]
                and (m["ts"] - last[-1]["ts"]).total_seconds() <= STITCH_GAP_SECONDS):
            last.append(m)
        else:
            units.append([m])
    return units


def is_vague(text: str) -> bool:
    t = text.strip()
    return len(t) < 60 or (len(t) < 160 and bool(VAGUE_WORDS.search(t)))


def pick_vision_images(units, cap: int):
    """Screenshots worth sending: those whose unit text doesn't explain itself."""
    picked = []
    for u in units:
        imgs = [i for m in u for i in m["images"]]
        if imgs and is_vague(" ".join(m["text"] for m in u)):
            picked.extend(imgs[:3])
    return picked[:cap]


def encode_image(path: Path) -> str:
    data, mime = path.read_bytes(), "image/png"
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((VISION_MAX_EDGE, VISION_MAX_EDGE))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=80)
            data, mime = buf.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001 — no Pillow / odd format: send the original
        ext = path.suffix.lower().lstrip(".")
        mime = f"image/{'jpeg' if ext in ('jpg', 'jpeg') else ext}"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def unit_parts(u, vision, enc):
    """One stitched unit as content parts: its text, then the screenshots sent for vision."""
    lines = [f"--- {u[0]['author']} ({u[0]['ts']:%Y-%m-%d %H:%M})"]
    for m in u:
        imgs = f"  {{images: {', '.join(m['images'])}}}" if m["images"] else ""
        lines.append(f"[{m['id']}] {m['text'] or '(no text)'}{imgs}")
    parts = [{"type": "text", "text": "\n".join(lines)}]
    for m in u:
        for iid in m["images"]:
            if iid in vision:
                parts.append({"type": "text", "text": f"{iid}:"})
                parts.append({"type": "image_url", "image_url": {"url": enc(iid)}})
    return parts


def build_content(units, images, vision, enc):
    n = sum(len(u) for u in units)
    sent = sum(1 for u in units for m in u for i in m["images"] if i in vision)
    content = [{"type": "text", "text":
                f"Messages ({n}), oldest first. Screenshots sent for you to see ({sent} of "
                f"{len(images)}) follow the message that posted them."}]
    for u in units:
        content += unit_parts(u, vision, enc)
    content.append({"type": "text", "text": "Return the JSON object now."})
    return content


def system_prompt() -> str:
    text = PROMPT_FILE.read_text()
    return re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL).strip()  # drop frontmatter


# ---------- model ----------

class ContentFilter(Exception):
    """Kimi's moderation rejected the prompt (HTTP 400, type content_filter)."""


def kimi_post(content, max_tokens, stream):
    key = os.environ.get("KIMI_API_KEY", "").strip()
    if not key:
        die("KIMI_API_KEY is not set.")
    base = os.environ.get("KIMI_BASE_URL", "").strip() or "https://api.moonshot.ai/v1"
    body = {
        "model": os.environ.get("KIMI_MODEL", "").strip() or "kimi-k3.1-pro",
        "messages": [{"role": "system", "content": system_prompt()},
                     {"role": "user", "content": content}],
        "response_format": {"type": "json_object"},
        "max_tokens": max_tokens,
        "reasoning_effort": os.environ.get("KIMI_REASONING_EFFORT", "").strip() or "low",
        "stream": stream,
    }
    for attempt in range(4):
        try:
            r = requests.post(f"{base.rstrip('/')}/chat/completions", json=body, stream=stream,
                              headers={"Authorization": f"Bearer {key}"}, timeout=(30, 600))
            if r.status_code == 400 and "content_filter" in r.text:
                raise ContentFilter(r.text[:300])
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
            if r.status_code != 200:
                die(f"Kimi API {r.status_code}: {r.text[:500]}")
            return r
        except (requests.RequestException, RuntimeError) as e:
            if attempt == 3:
                die(f"Kimi API failed after 4 tries: {e}")
            wait = 15 * (attempt + 1)
            print("Retrying triage", file=sys.stderr)
            time.sleep(wait)


def call_kimi(content) -> str:
    r = kimi_post(content, int(os.environ.get("KIMI_MAX_TOKENS", "") or "64000"),
                  stream=True)  # long generations; streaming keeps the connection alive
    out, reasoning, finish = [], 0, None
    for raw in r.iter_lines():
        line = raw.decode("utf-8")  # SSE often omits charset; requests would guess Latin-1
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        choice = json.loads(data)["choices"][0]
        delta = choice.get("delta", {})
        out.append(delta.get("content") or "")
        reasoning += len(delta.get("reasoning_content") or "")
        finish = choice.get("finish_reason") or finish
    if finish == "length":
        die(f"Model hit max_tokens before finishing ({reasoning} chars of reasoning, "
            f"{sum(map(len, out))} chars of answer) — raise KIMI_MAX_TOKENS or lower "
            f"KIMI_REASONING_EFFORT.")
    return "".join(out)


def parse_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            die("Model reply contained no JSON object.")
        return json.loads(text[start:end + 1])
