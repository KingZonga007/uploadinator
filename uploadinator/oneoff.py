"""One-off Facebook + Instagram posts (not Shorts): a Reel or a photo carousel at a set time.

Claude commits the media under media/<slug>/ and a request:
  {"command": "post", "id": "wrap-2026-reel", "kind": "reel", "when": "2026-12-10T11:30:00-07:00",
   "media": ["media/2026-wrapped/reel.mp4"], "caption": "...", "title": "..."}
  {"command": "post", "id": "wrap-2026-carousel", "kind": "carousel", "when": "...",
   "media": ["media/2026-wrapped/1.jpg", ...], "caption": "..."}

The request only queues the post in state/oneoff-posts.json. Each tick then schedules Facebook
(Meta holds it until the time) and publishes Instagram when it is due (Instagram has no scheduling).
Carousel images must be JPEG: Instagram fetches them from their public raw GitHub URL.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from uploadinator import shorts as S

POSTS = "oneoff-posts.json"
RAW_BASE = "https://raw.githubusercontent.com/KingZonga007/uploadinator/main/"
FB_MIN_AHEAD = timedelta(minutes=12)   # Meta refuses scheduled times closer than 10 minutes
KINDS = ("reel", "carousel")


def load(state: Path) -> dict:
    p = Path(state) / POSTS
    return json.loads(p.read_text()) if p.exists() else {}


def save(state: Path, posts: dict) -> None:
    Path(state).mkdir(parents=True, exist_ok=True)
    (Path(state) / POSTS).write_text(json.dumps(posts, indent=2))


def add(state: Path, req: dict, repo: Path = Path("."), now: Optional[datetime] = None) -> dict:
    """Validate and queue a post. Re-adding the same id replaces it only if nothing was posted yet."""
    now = now or datetime.now(timezone.utc)
    pid, kind = req.get("id"), req.get("kind")
    if not pid or kind not in KINDS:
        raise ValueError("post needs an id and kind 'reel' or 'carousel'")
    when = datetime.fromisoformat(req["when"])
    if when.tzinfo is None:
        raise ValueError("when needs a UTC offset, e.g. 2026-12-10T11:30:00-07:00")
    media = list(req.get("media") or [])
    if kind == "reel" and len(media) != 1:
        raise ValueError("a reel needs exactly one video")
    if kind == "carousel" and not 2 <= len(media) <= 10:
        raise ValueError("a carousel needs 2 to 10 images")
    if kind == "carousel" and any(not m.lower().endswith((".jpg", ".jpeg")) for m in media):
        raise ValueError("carousel images must be .jpg (Instagram only takes JPEG)")
    missing = [m for m in media if not (Path(repo) / m).exists()]
    if missing:
        raise FileNotFoundError(f"media not in repo: {missing}")
    if when < now:
        raise ValueError("when is in the past")
    posts = load(state)
    old = posts.get(pid)
    if old and (old.get("fb_id") or old.get("ig_id")):
        raise ValueError(f"{pid} already has posts; use a new id")
    posts[pid] = {"kind": kind, "when": when.isoformat(), "media": media, "caption": req.get("caption", ""),
                  "title": req.get("title", ""), "fb_id": None, "ig_id": None,
                  "fb_missed": False, "ig_missed": False, "errors": []}
    save(state, posts)
    return posts[pid]


def _err(p: dict, platform: str, e: Optional[Exception]) -> None:
    p["errors"] = [x for x in p["errors"] if not x.startswith(platform + ":")]
    if e is not None:
        p["errors"].append(f"{platform}: {S.redact(e)}")


def run(state: Path, client, now: Optional[datetime] = None, repo: Path = Path("."),
        echo: Callable = print) -> dict:
    """Schedule Facebook within 28 days; publish Instagram when due. Safe to run every tick."""
    now = now or datetime.now(timezone.utc)
    posts = load(state)
    for pid, p in posts.items():
        when = datetime.fromisoformat(p["when"])
        paths = [str(Path(repo) / m) for m in p["media"]]
        if not p["fb_id"] and not p["fb_missed"]:
            if when - now < FB_MIN_AHEAD:
                p["fb_missed"] = True
                p["errors"].append("facebook: post time too close or passed before scheduling")
            elif when - now < S.FB_MAX_AHEAD:
                try:
                    echo(f"Facebook schedule: {pid}")
                    if p["kind"] == "reel":
                        p["fb_id"] = client.fb_schedule(paths[0], p["caption"], p["title"], when)
                    else:
                        p["fb_id"] = client.fb_photos_post(paths, p["caption"], when)
                    _err(p, "facebook", None)
                except Exception as e:  # noqa: BLE001
                    _err(p, "facebook", e)
                    echo(f"  FAILED {pid}: {S.redact(e)}")
            save(state, posts)
        if not p["ig_id"] and not p["ig_missed"]:
            if now - when > S.IG_GIVE_UP:
                p["ig_missed"] = True
                p["errors"].append("instagram: missed post time by more than 6 hours")
            elif when - now <= S.IG_LEAD:
                try:
                    echo(f"Instagram publish: {pid}")
                    if p["kind"] == "reel":
                        p["ig_id"] = client.ig_publish(paths[0], p["caption"], when)
                    else:
                        p["ig_id"] = client.ig_carousel([RAW_BASE + m for m in p["media"]], p["caption"], when)
                    _err(p, "instagram", None)
                except Exception as e:  # noqa: BLE001
                    _err(p, "instagram", e)
                    echo(f"  FAILED {pid}: {S.redact(e)}")
            save(state, posts)
    return posts
