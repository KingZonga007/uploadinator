"""YouTube comment auto-replies for the WCR channel, driven by a comment matrix.

Matrix file (comment_matrix.json next to .env):
  {"rules": [{"name": "praise", "match": ["amen", "praise", "beautiful"],
              "replies": ["Amen! Thanks for worshiping with us.", "..."]}],
   "default": ["Thank you for watching!"]}
A comment gets the first rule whose any keyword appears (case-insensitive);
otherwise a default reply. Comments that look like questions, complaints,
spam or links are never auto-replied: they go to the flagged list for Ryan.

Likes and creator hearts are not in the YouTube API; replied comments are
listed in to_heart so Claude can heart/like them in YouTube Studio.
"""
from __future__ import annotations

import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

STATE_NAME = "comments-state.json"
MATRIX_NAME = "comment_matrix.json"

FLAG_WORDS = [
    "?", "http", "www.", ".com", "whatsapp", "telegram", "dm me", "crypto", "bitcoin",
    "hate", "heresy", "heretic", "false teacher", "wrong", "disagree", "unsubscribe",
    "scam", "fake", "pray for me", "prayer request", "please pray", "sick", "cancer",
    "died", "passed away", "suicide", "depressed", "help me",
    # negative or inappropriate
    "stupid", "dumb", "terrible", "awful", "worst", "boring", "cringe", "sucks", "garbage",
    "trash", "shut up", "idiot", "fool", "demon", "satan", "cult", "lies", "liar", "hypocrite",
    "fuck", "shit", "damn", "bitch", "ass", "hell no", "sex", "porn", "nude", "onlyfans",
    "kill", "die", "ugly", "boo", "dislike", "worthless", "nonsense", "blasphemy",
]


def load_matrix(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    m = json.loads(path.read_text())
    if not m.get("rules") and not m.get("default"):
        return None
    return m


def should_flag(text: str) -> Optional[str]:
    t = text.lower()
    for w in FLAG_WORDS:
        hit = re.search(rf"\b{re.escape(w)}\b", t) if re.fullmatch(r"[a-z ]+", w) else w in t
        if hit:
            return f"contains '{w}'"
    if len(t.strip()) < 2:
        return "empty"
    return None


def pick_reply(text: str, matrix: dict, rng=random, with_suffix: bool = True) -> Optional[str]:
    base = _pick_base(text, matrix, rng)
    if not base:
        return None
    return base + matrix.get("suffix", "") if with_suffix else base


def _pick_base(text: str, matrix: dict, rng=random) -> Optional[str]:
    t = text.lower()
    for rule in matrix.get("rules", []):
        if any(re.search(rf"\b{re.escape(k.lower())}\b", t) for k in rule.get("match", [])):
            return rng.choice(rule["replies"])
    default = matrix.get("default") or []
    return rng.choice(default) if default else None


def load_state(folder: Path) -> dict:
    p = Path(folder) / STATE_NAME
    if p.exists():
        return json.loads(p.read_text())
    return {"since": None, "handled": [], "to_heart": [], "flagged": [], "last_run": None, "linked": []}


def save_state(folder: Path, st: dict) -> None:
    st["handled"] = st["handled"][-5000:]
    (Path(folder) / STATE_NAME).write_text(json.dumps(st, indent=2))


def fetch_threads(service, channel_id: str, max_pages: int = 3):
    token, out = None, []
    for _ in range(max_pages):
        r = service.commentThreads().list(
            part="snippet,replies", allThreadsRelatedToChannelId=channel_id,
            order="time", maxResults=100, pageToken=token, textFormat="plainText").execute()
        out.extend(r.get("items", []))
        token = r.get("nextPageToken")
        if not token:
            break
    return out


def run(folder: Path, service, matrix: Optional[dict], now: Optional[datetime] = None,
        dry_run: bool = False, echo=print) -> dict:
    """Reply to new top-level comments. First run only records a start time."""
    folder = Path(folder)
    now = now or datetime.now(timezone.utc)
    st = load_state(folder)
    if st["since"] is None:
        st["since"] = now.isoformat()
        st["last_run"] = now.isoformat()
        save_state(folder, st)
        echo("First run: only comments posted from now on will get replies.")
        return st
    if matrix is None:
        echo("No comment matrix loaded yet; nothing replied.")
        return st
    ch = service.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    since = datetime.fromisoformat(st["since"])
    handled = set(st["handled"])
    for th in reversed(fetch_threads(service, ch)):
        top = th["snippet"]["topLevelComment"]
        cid, sn = top["id"], top["snippet"]
        if cid in handled:
            continue
        published = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
        if published < since or sn.get("authorChannelId", {}).get("value") == ch:
            continue
        replies = th.get("replies", {}).get("comments", [])
        if any(r["snippet"].get("authorChannelId", {}).get("value") == ch for r in replies):
            handled.add(cid)
            continue
        text, video = sn.get("textDisplay", ""), sn.get("videoId")
        reason = should_flag(text)
        if reason:
            st["flagged"].append({"id": cid, "video": video, "author": sn.get("authorDisplayName"),
                                  "text": text[:300], "reason": reason})
            handled.add(cid)
            continue
        author = sn.get("authorChannelId", {}).get("value") or sn.get("authorDisplayName")
        linked = set(st.setdefault("linked", []))
        reply = pick_reply(text, matrix, with_suffix=author not in linked)
        if not reply:
            handled.add(cid)
            continue
        if not dry_run:
            service.comments().insert(part="snippet", body={
                "snippet": {"parentId": cid, "textOriginal": reply}}).execute()
        echo(f"Replied to {sn.get('authorDisplayName')}: {reply}")
        if author not in linked:
            st["linked"].append(author)
        st["to_heart"].append({"id": cid, "video": video, "text": text[:120]})
        handled.add(cid)
    st["handled"] = list(handled)
    st["last_run"] = now.isoformat()
    save_state(folder, st)
    return st
