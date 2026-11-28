"""Morning Devotional written posts for the WCR Facebook Page.

Mondays and Fridays at 11:00 Arizona, oldest published devotional first, until caught up.
Each post: "<Title> | <Opening ref> Devotional", the reflection paragraphs, the speaker's
first name, and "Morning Devotional #<n>", with a branded verse card image.
Posts are scheduled on Facebook's side up to 28 days ahead, so nothing needs to run at post time.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Phoenix")
RAW = "https://raw.githubusercontent.com/KingZonga007/wcr-site/main/src/data"
STATE_NAME = "devo-posts-state.json"
POST_DAYS = (0, 4)          # Monday, Friday
POST_TIME = (11, 0)
AHEAD = timedelta(days=28)
CARD_STYLES = ("stage", "brick", "spotlight")   # rotate in this order


def post_text(dev: dict) -> str:
    title = f"{dev['title']} | {dev['opening']} Devotional"
    body = "\n\n".join(p.strip() for p in dev.get("exhortation", []) if p.strip())
    first = (dev.get("speaker") or "").split()[0] if dev.get("speaker") else ""
    tail = "\n".join(x for x in (first, f"Morning Devotional #{dev['number']}") if x)
    return f"{title}\n\n{body}\n\n{tail}"


def slots(start: date, until: datetime):
    d = start
    while True:
        if d.weekday() in POST_DAYS:
            t = datetime(d.year, d.month, d.day, *POST_TIME, tzinfo=TZ)
            if t > until:
                return
            yield t
        d += timedelta(days=1)


def load_state(folder: Path) -> dict:
    p = Path(folder) / STATE_NAME
    return json.loads(p.read_text()) if p.exists() else {"start": None, "posts": {}}


def save_state(folder: Path, st: dict) -> None:
    (Path(folder) / STATE_NAME).write_text(json.dumps(st, indent=2))


def default_fetch(url: str) -> Optional[str]:
    import requests
    r = requests.get(url, timeout=30)
    return r.text if r.status_code == 200 else None


def run(folder: Path, poster, render_card: Callable, fetch: Callable = default_fetch,
        now: Optional[datetime] = None, echo=print) -> dict:
    """Fill every open Mon/Fri slot in the next 28 days with the next unposted devotional.

    poster(image_path, message, when) -> post id.  render_card(title, ref, number, out) -> path.
    """
    folder = Path(folder)
    now = now or datetime.now(timezone.utc)
    st = load_state(folder)
    if not st["start"]:
        st["start"] = now.astimezone(TZ).date().isoformat()
    taken = {v["slot"] for v in st["posts"].values()}
    open_slots = [s for s in slots(date.fromisoformat(st["start"]), now + AHEAD)
                  if s.isoformat() not in taken and s - now > timedelta(minutes=30)]
    if not open_slots:
        save_state(folder, st)
        return st
    episodes = json.loads(fetch(f"{RAW}/episodes.json") or "[]")
    numbers = sorted(int(e["number"]) for e in episodes)
    done = {int(k) for k in st["posts"]}
    for slot in open_slots:
        dev = None
        for n in numbers:
            if n in done:
                continue
            raw = fetch(f"{RAW}/devotionals/{n}.json")
            done.add(n)  # skip episodes without a devotional on later passes in this run
            if not raw:
                continue
            d = json.loads(raw)
            if d.get("status") == "published" and d.get("exhortation"):
                dev = d
                break
        if dev is None:
            echo("Caught up: no unposted published devotionals.")
            break
        n = int(dev["number"])
        style = CARD_STYLES[len(st["posts"]) % len(CARD_STYLES)]
        card = render_card(dev["title"], dev["opening"], n, folder / "devo_cards" / f"{n}.jpg", style=style)
        try:
            pid = poster(str(card), post_text(dev), slot)
        except Exception as e:  # leave the slot open; retried next run
            done.discard(n)
            echo(f"FAILED #{n}: {e}")
            break
        st["posts"][str(n)] = {"slot": slot.isoformat(), "fb_id": pid, "title": dev["title"], "style": style}
        save_state(folder, st)
        echo(f"Scheduled #{n} {dev['title']} for {slot:%a %b %d %I:%M %p}")
    save_state(folder, st)
    return st


def reset_future(folder: Path, delete: Callable, now: Optional[datetime] = None, echo=print) -> list:
    """Delete still-scheduled posts (slot in the future) so they can be rescheduled."""
    now = now or datetime.now(timezone.utc)
    st = load_state(folder)
    removed = []
    for n, v in sorted(st["posts"].items(), key=lambda kv: kv[1]["slot"]):
        if datetime.fromisoformat(v["slot"]) - now > timedelta(minutes=15):
            delete(v["fb_id"])
            removed.append(int(n))
            del st["posts"][n]
            save_state(folder, st)
            echo(f"Removed scheduled #{n} {v['title']}")
    return removed
