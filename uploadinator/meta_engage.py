"""Facebook Page and Instagram comment engine for WCR (Meta Graph API only, no browser).

collect (every 2 hours in the tick, or the "meta-collect" request):
  - reads new comments on recent Page posts/Reels and Instagram media
  - likes positive Facebook comments as the Page (Instagram has no comment-like endpoint)
  - hides obvious spam (links, crypto, "DM me") and lists it for Ryan to review
  - flags questions, prayer requests and negative comments for Ryan (no action)
  - queues positive comments for a personalized reply
  The queue and flags hold commenters' names and words, so they go only to a private Drive file
  (cloud.json "meta_queue_file"), never into this public repo. state/meta-engage.json keeps only
  comment ids and hashed author ids.

reply (the "meta-reply" request, written by Claude from the queue):
  Meta's App Development Guidelines ask that automated comments be tailored to each person, so
  replies are written per comment by Claude, never picked from a fixed list. A batch is refused if
  two replies are identical. Optional private reply: one Messenger/Instagram DM per comment, within
  7 days of the comment.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from uploadinator.comments import should_flag

STATE_NAME = "meta-engage.json"
POST_WINDOW = timedelta(days=21)      # look at comments on posts this recent
REPLY_WINDOW = timedelta(days=7)      # stop queueing a comment after this long
PRIVATE_WINDOW = timedelta(days=7)    # Meta's limit for private replies
MAX_REPLIES = 40                      # per request, so the Page never bursts
MAX_LEN = 400

SPAM = ["http", "www.", ".com", ".net", "whatsapp", "telegram", "crypto", "bitcoin", "forex",
        "investment", "invest with", "dm me", "inbox me", "message me", "onlyfans", "porn", "nude",
        "giveaway winner", "claim your", "cash app", "cashapp"]
# A link to WCR's own places is not spam.
SAFE_LINKS = ["westcoastrevival", "linktr.ee/westcoastrevival", "youtube.com/@westcoastrevival"]


def spam_reason(text: str) -> Optional[str]:
    t = (text or "").lower()
    if any(s in t for s in SAFE_LINKS):
        return None
    for w in SPAM:
        if w in t:
            return f"spam: '{w}'"
    return None


def author_key(platform: str, author_id: str) -> str:
    """Hashed author id: lets the public state remember 'already linked' without naming anyone."""
    return hashlib.sha256(f"{platform}:{author_id}".encode()).hexdigest()[:16]


def load_state(folder: Path) -> dict:
    p = Path(folder) / STATE_NAME
    if p.exists():
        return json.loads(p.read_text())
    return {"since": None, "handled": [], "liked": [], "hidden": [], "linked": [], "last_collect": None,
            "last_reply": None}


def save_state(folder: Path, st: dict) -> None:
    for k in ("handled", "liked", "hidden"):
        st[k] = st[k][-8000:]
    (Path(folder) / STATE_NAME).write_text(json.dumps(st, indent=2))


def _ts(s: str) -> datetime:
    """Graph timestamps: 2026-12-04T19:00:00+0000."""
    s = s.replace("Z", "+00:00")
    if re.search(r"[+-]\d{4}$", s):
        s = s[:-2] + ":" + s[-2:]
    return datetime.fromisoformat(s)


class Graph:
    """Small Graph API helper on top of the Shorts MetaClient (same token and http)."""

    def __init__(self, meta, graph_url: Optional[str] = None):
        from uploadinator.shorts import GRAPH
        self.meta, self.url = meta, graph_url or GRAPH

    def get(self, path: str, **params) -> dict:
        params["access_token"] = self.meta.token
        return self.meta._check(self.meta.http.get(f"{self.url}/{path}", params=params, timeout=60))

    def post(self, path: str, **data) -> dict:
        data["access_token"] = self.meta.token
        return self.meta._check(self.meta.http.post(f"{self.url}/{path}", data=data, timeout=60))

    def post_json(self, path: str, body: dict) -> dict:
        return self.meta._check(self.meta.http.post(
            f"{self.url}/{path}", params={"access_token": self.meta.token}, json=body, timeout=60))

    def pages(self, path: str, limit_pages: int = 3, **params) -> list[dict]:
        out = []
        r = self.get(path, **params)
        for _ in range(limit_pages):
            out.extend(r.get("data", []))
            nxt = r.get("paging", {}).get("next")
            if not nxt or not r.get("data"):
                break
            r = self.meta._check(self.meta.http.get(nxt, timeout=60))
        return out


# ---------- reading comments ----------

FB_FIELDS = ("id,message,created_time,from{id,name},can_reply_privately,user_likes,"
             "comments.limit(50){from{id}}")
IG_FIELDS = "id,text,timestamp,username,from{id,username},replies{username,from{id}}"


def fb_comments(g: Graph, page_id: str, now: datetime) -> list[dict]:
    since = int((now - POST_WINDOW).timestamp())
    objs = {}
    for p in g.pages(f"{page_id}/posts", fields="id,created_time,message", since=since, limit=50):
        objs[p["id"]] = (p.get("message") or "")[:150]
    try:  # Reels are also listed here; their comments live on the video id
        for v in g.pages(f"{page_id}/video_reels", fields="id,description,updated_time", limit=25, limit_pages=1):
            if _ts(v.get("updated_time", now.isoformat())) >= now - POST_WINDOW:
                objs.setdefault(v["id"], (v.get("description") or "")[:150])
    except RuntimeError:
        pass
    out = []
    for oid, caption in objs.items():
        try:
            items = g.pages(f"{oid}/comments", fields=FB_FIELDS, filter="toplevel",
                            order="reverse_chronological", limit=100, limit_pages=2)
        except RuntimeError as e:
            # A Reel scheduled ahead by the Shorts pipeline is listed before it is live, and Meta
            # answers #100 for its comments. Skip that one object; any other error still counts.
            if "(#100)" in str(e):
                continue
            raise
        for c in items:
            frm = c.get("from") or {}
            replies = (c.get("comments") or {}).get("data", [])
            out.append({
                "platform": "facebook", "id": c["id"], "post": oid, "post_text": caption,
                "text": c.get("message") or "", "created": c["created_time"],
                "author_id": frm.get("id"), "author": frm.get("name"),
                "own": frm.get("id") == page_id,
                "page_replied": any((r.get("from") or {}).get("id") == page_id for r in replies),
                "page_liked": bool(c.get("user_likes")),
                "can_private": bool(c.get("can_reply_privately")),
            })
    return out


def ig_comments(g: Graph, ig_id: str, now: datetime, ig_username: Optional[str] = None) -> list[dict]:
    out = []
    for m in g.pages(f"{ig_id}/media", fields="id,caption,timestamp,permalink", limit=30, limit_pages=1):
        if _ts(m["timestamp"]) < now - POST_WINDOW:
            continue
        for c in g.pages(f"{m['id']}/comments", fields=IG_FIELDS, limit=50, limit_pages=2):
            frm = c.get("from") or {}
            replies = (c.get("replies") or {}).get("data", [])
            out.append({
                "platform": "instagram", "id": c["id"], "post": m["id"],
                "post_text": (m.get("caption") or "")[:150], "text": c.get("text") or "",
                "created": c["timestamp"], "author_id": frm.get("id") or c.get("username"),
                "author": c.get("username"),
                "own": bool(ig_username) and c.get("username") == ig_username,
                "page_replied": bool(ig_username) and any(r.get("username") == ig_username for r in replies),
                "page_liked": False, "can_private": True,
            })
    return out


# ---------- collect ----------

def collect(folder: Path, g: Graph, page_id: str, ig_id: Optional[str], now: Optional[datetime] = None,
            write_private: Optional[Callable[[dict], None]] = None, echo=print,
            ig_username: Optional[str] = None, previous: Optional[dict] = None) -> dict:
    """Like, hide, flag and queue. Returns a summary safe for the public repo."""
    folder = Path(folder)
    now = now or datetime.now(timezone.utc)
    st = load_state(folder)
    if st["since"] is None:
        st["since"] = now.isoformat()
        st["last_collect"] = now.isoformat()
        save_state(folder, st)
        echo("First run: only comments posted from now on are handled.")
        write_private and write_private({"updated": now.isoformat(), "queue": [], "flagged": [], "hidden": []})
        return {"first_run": True}
    since = datetime.fromisoformat(st["since"])
    handled, liked, hidden = set(st["handled"]), set(st["liked"]), set(st["hidden"])
    linked = set(st["linked"])
    errors: list[str] = []

    comments = []
    for name, fn in (("facebook", lambda: fb_comments(g, page_id, now)),
                     ("instagram", lambda: ig_comments(g, ig_id, now, ig_username) if ig_id else [])):
        try:
            comments += fn()
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name} read: {e}")

    queue, flagged, hid = [], [], []
    counts = {"liked": 0, "hidden": 0, "flagged": 0, "queued": 0}
    seen: set[str] = set()
    for c in sorted(comments, key=lambda c: c["created"]):
        cid = c["id"]
        if cid in seen:  # a Reel is listed both as a post and as a reel
            continue
        seen.add(cid)
        created = _ts(c["created"])
        if cid in handled or c["own"] or created < since:
            continue
        if c["page_replied"]:
            handled.add(cid)
            continue
        # Facebook often hides who commented; then "first time" is unknown, not shared by everyone.
        key = author_key(c["platform"], c["author_id"]) if c["author_id"] else None
        text = c["text"]
        spam = spam_reason(text)
        if spam:
            if cid not in hidden:
                try:
                    if c["platform"] == "facebook":
                        g.post(cid, is_hidden="true")
                    else:
                        g.post(cid, hide="true")
                    hidden.add(cid)
                    counts["hidden"] += 1
                except Exception as e:  # noqa: BLE001
                    errors.append(f"hide {cid}: {e}")
            hid.append(_private_view(c, spam))
            handled.add(cid)
            continue
        reason = should_flag(text)
        if reason:
            flagged.append(_private_view(c, reason))
            counts["flagged"] += 1
            handled.add(cid)
            continue
        if c["platform"] == "facebook" and cid not in liked and not c["page_liked"]:
            try:
                g.post(f"{cid}/likes")
                liked.add(cid)
                counts["liked"] += 1
            except Exception as e:  # noqa: BLE001
                errors.append(f"like {cid}: {e}")
        if now - created > REPLY_WINDOW:
            handled.add(cid)  # too old to answer now; liked is enough
            continue
        v = _private_view(c, None)
        v["first_time"] = (key not in linked) if key else None
        v["author_key"] = key
        v["private_ok"] = c["can_private"] and now - created < PRIVATE_WINDOW
        queue.append(v)
        counts["queued"] += 1

    st.update(handled=list(handled), liked=list(liked), hidden=list(hidden), last_collect=now.isoformat())
    save_state(folder, st)
    # Keep a week of flagged and hidden items in the private file so none are missed between runs.
    keep = now - timedelta(days=7)
    for name, items in (("flagged", flagged), ("hidden", hid)):
        ids = {i["id"] for i in items}
        for old in (previous or {}).get(name, []):
            if old["id"] not in ids and _ts(old["created"]) >= keep:
                items.append(old)
        items.sort(key=lambda i: i["created"])
    if write_private:
        write_private({"updated": now.isoformat(), "queue": queue, "flagged": flagged, "hidden": hid,
                       "rules": "Write each reply for that person. See uploadinator/meta_engage.py."})
    for e in errors:
        echo(f"ERROR {e}")
    return {**counts, "errors": errors}


def _private_view(c: dict, reason: Optional[str]) -> dict:
    v = {k: c[k] for k in ("platform", "id", "post", "post_text", "text", "created", "author")}
    first = (c.get("author") or "").split(" ")[0] if c["platform"] == "facebook" else ""
    v["first_name"] = first
    if reason:
        v["reason"] = reason
    return v


# ---------- reply ----------

def validate(replies: list[dict]) -> None:
    if len(replies) > MAX_REPLIES:
        raise ValueError(f"at most {MAX_REPLIES} replies per request")
    seen = set()
    for r in replies:
        if r.get("platform") not in ("facebook", "instagram") or not r.get("id"):
            raise ValueError(f"reply needs platform facebook|instagram and id: {r}")
        for field in ("message", "private"):
            msg = r.get(field)
            if msg is None:
                continue
            if not msg.strip() or len(msg) > MAX_LEN:
                raise ValueError(f"{field} for {r['id']} is empty or over {MAX_LEN} characters")
            if "—" in msg:
                raise ValueError(f"{field} for {r['id']} has an em dash")
        if not r.get("message") and not r.get("private"):
            raise ValueError(f"reply {r['id']} has no message or private text")
        m = (r.get("message") or "").strip().lower()
        if m and m in seen:
            raise ValueError(f"duplicate reply text {r['message']!r}: each reply must be written for that person")
        seen.add(m)


def no_reply_reason(g: Graph, r: dict, page_id: str, ig_id: Optional[str]) -> Optional[str]:
    """Ryan's rule: one reply per comment and never a reply to a reply. Read the comment as it is now,
    so the rule holds whatever the request says."""
    if r["platform"] == "facebook":
        c = g.get(r["id"], fields="parent{id},comments.limit(100){from{id}}")
        if c.get("parent"):
            return "it is a reply"
        answered = any((x.get("from") or {}).get("id") == page_id
                       for x in (c.get("comments") or {}).get("data", []))
    else:
        c = g.get(r["id"], fields="parent_id,replies{username,from{id}}")
        if c.get("parent_id"):
            return "it is a reply"
        answers = (c.get("replies") or {}).get("data", [])
        answered = False
        if answers and ig_id:  # WCR's own reply is recognised by account id or username
            me = g.get(ig_id, fields="username").get("username")
            answered = any((x.get("from") or {}).get("id") == ig_id or (me and x.get("username") == me)
                           for x in answers)
    return "already answered" if answered else None


def check(g: Graph, page_id: str, ig_id: Optional[str], comments: list[dict]) -> dict:
    """Read-only: what the one-reply check says for these comments right now. Posts and saves nothing."""
    checked, errors = [], []
    for c in comments:
        try:
            checked.append({"id": c["id"], "would_skip": no_reply_reason(g, c, page_id, ig_id)})
        except Exception as e:  # noqa: BLE001
            errors.append(f"{c.get('id')}: {e}")
    return {"checked": checked, "errors": errors}


def reply(folder: Path, g: Graph, page_id: str, replies: list[dict], now: Optional[datetime] = None,
          echo=print, ig_id: Optional[str] = None) -> dict:
    """Post Claude-written replies: one per comment, only on top-level comments. "force" answers a
    comment collect marked handled (a flagged one); it never allows a second reply."""
    validate(replies)
    folder = Path(folder)
    now = now or datetime.now(timezone.utc)
    st = load_state(folder)
    handled, linked = set(st["handled"]), set(st["linked"])
    done, skipped, errors = [], [], []
    for r in replies:
        cid = r["id"]
        if cid in done or (cid in handled and not r.get("force")):
            skipped.append(cid)
            continue
        try:
            why = no_reply_reason(g, r, page_id, ig_id)
            if why:
                skipped.append(cid)
                handled.add(cid)
                echo(f"No reply on {r['platform']} {cid}: {why}")
                continue
            if r.get("message"):
                if r["platform"] == "facebook":
                    g.post(f"{cid}/comments", message=r["message"])
                else:
                    g.post(f"{cid}/replies", message=r["message"])
            if r.get("private"):
                g.post_json(f"{page_id}/messages", {"recipient": {"comment_id": cid},
                                                    "message": {"text": r["private"]}})
            handled.add(cid)
            if r.get("author_key"):
                linked.add(r["author_key"])
            done.append(cid)
            echo(f"Replied on {r['platform']} {cid}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{cid}: {e}")
    st.update(handled=list(handled), linked=list(linked), last_reply=now.isoformat())
    save_state(folder, st)
    return {"replied": len(done), "skipped": skipped, "errors": errors}


def hide(folder: Path, g: Graph, items: list[dict]) -> dict:
    """Hide comments Ryan asked to hide (reversible in Business Suite)."""
    st = load_state(folder)
    done, errors = [], []
    for it in items:
        try:
            if it["platform"] == "facebook":
                g.post(it["id"], is_hidden="true")
            else:
                g.post(it["id"], hide="true")
            done.append(it["id"])
        except Exception as e:  # noqa: BLE001
            errors.append(f"{it.get('id')}: {e}")
    st["hidden"] = list(set(st["hidden"]) | set(done))
    st["handled"] = list(set(st["handled"]) | set(done))
    save_state(folder, st)
    return {"hidden": len(done), "errors": errors}


def flag_done(folder: Path, ids: list[str]) -> None:
    """Mark ids handled without a reply (for example flagged items Ryan answered himself)."""
    st = load_state(folder)
    st["handled"] = list(set(st["handled"]) | set(ids))
    save_state(folder, st)


def token_info(g: Graph) -> dict:
    """Scopes and expiry of the Page token, so missing permissions show up before they fail."""
    d = g.get("debug_token", input_token=g.meta.token).get("data", {})
    exp = d.get("expires_at") or 0
    return {"type": d.get("type"), "valid": d.get("is_valid"), "scopes": sorted(d.get("scopes", [])),
            "expires": "never" if not exp else datetime.fromtimestamp(exp, timezone.utc).isoformat()}


NEEDED_SCOPES = ["pages_read_engagement", "pages_manage_engagement", "pages_read_user_content",
                 "instagram_basic", "instagram_manage_comments", "read_insights", "instagram_manage_insights"]
OPTIONAL_SCOPES = ["pages_messaging", "instagram_manage_messages"]


def resolve_page_token(page_id: str, token: str, http=None, graph_url: Optional[str] = None) -> str:
    """META_PAGE_TOKEN may hold a never-expiring user token; Page actions need the Page's own token,
    which Meta returns for that user. A Page token is used as is."""
    from uploadinator.shorts import GRAPH
    if http is None:
        import requests as http  # noqa: N812
    try:
        r = http.get(f"{graph_url or GRAPH}/{page_id}", params={"fields": "access_token",
                                                                "access_token": token}, timeout=30)
        data = r.json() if r.content else {}
        if r.status_code < 400 and data.get("access_token"):
            return data["access_token"]
    except Exception:  # noqa: BLE001
        pass
    return token
