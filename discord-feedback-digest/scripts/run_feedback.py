"""Manual entry point for both incremental collection and historical replay."""
import importlib
import json
import os
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

from feedback_drive import CHANNELS, Drive, records, require, source

fetch = importlib.import_module("discord-feedback-fetch")
digest = importlib.import_module("discord-feedback-digest")


def classify(rows, stage):
    (stage / "messages.json").write_text(json.dumps(rows))
    msgs, images = digest.load_messages(stage)
    units = digest.stitch(msgs)
    vision = set(digest.pick_vision_images(units, 80))
    content = digest.build_content(units, images, vision,
                                   lambda i: digest.encode_image(images[i]["src"]))
    return records(rows, digest.parse_json(digest.call_kimi(content)))


def process(rows, drive, stage, done, shots, incremental, analyze=classify):
    pending = {}
    for r in rows:
        key = source(r)
        if key not in done:
            pending[key] = r
    batch = []
    for row in sorted(pending.values(), key=lambda r: int(r["id"])):
        if batch and (len(batch) >= 10 or sum(2 + len(r["images"]) for r in batch + [row]) > 27):
            drive.publish(batch, analyze(batch, stage), shots, incremental)
            done.update(map(source, batch))
            batch = []
        batch.append(row)
    if batch:
        drive.publish(batch, analyze(batch, stage), shots, incremental)
        done.update(map(source, batch))


def main():
    full = os.getenv("FULL_HISTORY_CHANNEL", "")
    hours = os.getenv("HOURS", "")
    require(not full or full in CHANNELS and not hours, "Invalid backfill channel or window")
    require(not hours or hours.isdecimal() and 0 < int(hours) <= 87600, "Invalid window")
    require(os.environ.get("FEEDBACK_APPROVAL") == "mother-only-retention-kimi-approved",
            "Confirm channel, retention and processing approval")
    require(os.getenv("KIMI_BASE_URL", "").rstrip("/") in
            ("", "https://api.moonshot.ai/v1", "https://api.moonshot.cn/v1"), "Unexpected model endpoint")
    token = fetch.get_token()
    drive = Drive()
    done, shots = drive.inventory()
    for channel in ([full] if full else CHANNELS):
        guild = fetch.get_guild_id(channel, token)
        require(guild.isdecimal(), "Guild unavailable")
        if full or hours:
            start = (datetime.now(timezone.utc) - timedelta(hours=int(hours))
                     if hours else datetime(2015, 1, 1, tzinfo=timezone.utc))
            messages = fetch.fetch_messages(channel, token, start, max_pages=10000)
        else:
            messages = fetch.fetch_after(channel, token, str(drive.watermarks[channel]))
        messages = [m for m in messages if f"discord:{channel}:{m['id']}" not in done]
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory)
            rows = fetch.download_images(messages, channel, stage / "images", guild)
            for row in rows:
                row["channel"] = channel
            process(rows, drive, stage, done, shots, not (full or hours))
    print("Drive publication verified. No repository changes.")


if __name__ == "__main__":
    try:
        main()
    except (Exception, SystemExit) as error:
        # No response bodies, user text, URLs or attachment names in CI logs.
        raise SystemExit(f"Feedback stopped ({type(error).__name__}). Check access and retry.") from None
