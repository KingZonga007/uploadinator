"""WCR Shorts pipeline: plan, YouTube upload, progress log, move to Posted.

File names: "<episode><E|W> <hook>.mp4", e.g. "134E God is good.mp4".
Episode data (scripture, full-episode YouTube ID) comes from the WCR site repo.

Flow for one batch (Claude drives it):
  shorts plan    --folder F --start YYYY-MM-DD   write the plan into F/upload-log.json
  shorts youtube --folder F                      upload + schedule + playlist (API)
  [Claude sets Related video in Studio]          shorts mark --folder F --file X --step related
  [Claude schedules reel in Business Suite]      shorts mark --folder F --file X --step meta
  shorts finish  --folder F                      move fully done files to F/Posted
"""
from __future__ import annotations

import json
import re
import subprocess
import shutil
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Phoenix")
EPISODES_URL = "https://raw.githubusercontent.com/KingZonga007/wcr-site/main/src/data/episodes.json"
LOG_NAME = "upload-log.json"
POSTED_DIR = "Posted"
PLAYLIST_TITLE = "Worship is Warfare Shorts"
BAND = "West Coast Revival"
VIDEO_EXT = {".mp4", ".mov", ".m4v"}
NAME_RE = re.compile(r"^\s*(\d+)\s*([EWew])\s+(.+?)\s*$")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

HASHTAGS = {
    "E": "#MorningDevotional #DailyEncouragement #WordOfGod #ChristianInspiration #shorts",
    "W": "#WorshipMusic #LiveWorship #PraiseAndWorship #BeholdOurGod #shorts",
}
YT_CATEGORY = {"E": "22", "W": "10"}  # People & Blogs, Music
YT_TAGS = {
    "E": ["Morning Devotional", "West Coast Revival", "Daily Encouragement", "Word of God", "Christian Inspiration"],
    "W": ["West Coast Revival", "Worship Music", "Live Worship", "Praise and Worship", "Behold Our God"],
}

# Arizona time. YouTube: Buffer 2026 Shorts data. Meta: one joint FB+IG post,
# so one time in the overlap of Sprout Social 2026 Facebook and Instagram windows.
POST_TIMES = {
    "youtube": {"Mon": "16:00", "Tue": "18:00", "Wed": "18:00", "Thu": "18:00", "Fri": "15:00", "Sat": "10:00", "Sun": "16:00"},
    "meta":    {"Mon": "12:00", "Tue": "12:00", "Wed": "13:00", "Thu": "11:30", "Fri": "11:00", "Sat": "10:00", "Sun": "12:00"},
}

STEPS = ("youtube", "related", "meta")


@dataclass
class Short:
    file: str
    episode: int
    kind: str          # "E" or "W"
    hook: str
    day: str           # YYYY-MM-DD
    youtube_at: str    # ISO, Arizona time
    meta_at: str
    title: str
    description: str
    meta_caption: str
    scripture: Optional[str]
    episode_video_id: Optional[str]
    episode_url: Optional[str]
    youtube_video_id: Optional[str] = None
    playlist_done: bool = False
    related_done: bool = False
    meta_done: bool = False
    fb_post_id: Optional[str] = None
    ig_post_id: Optional[str] = None
    fb_missed: bool = False
    ig_missed: bool = False
    errors: list = field(default_factory=list)

    def done(self) -> bool:
        return bool(self.youtube_video_id) and self.playlist_done and self.related_done and self.meta_done


# ---------- parsing and text ----------

def parse_name(name: str):
    """Return (episode, kind, hook) or raise ValueError with a plain reason."""
    stem = Path(name).stem
    m = NAME_RE.match(stem)
    if not m:
        raise ValueError(f"'{name}': name must look like '134E Your title' or '134W Your title'")
    return int(m.group(1)), m.group(2).upper(), m.group(3).strip()


def build_title(hook: str, kind: str, scripture: Optional[str]) -> str:
    parts = [hook]
    if kind == "E" and scripture:
        parts.append(scripture)
    parts.append(BAND)
    title = " | ".join(parts)
    if len(title) > 100 and kind == "E" and scripture:
        title = f"{hook} | {BAND}"
    if len(title) > 100:
        title = hook[:100]
    return title


def build_description(episode: int, kind: str) -> str:
    return f"Morning Devotional #{episode}\n{HASHTAGS[kind]}"


def first_scripture(ep: Optional[dict]) -> Optional[str]:
    if not ep:
        return None
    refs = ep.get("scripture") or []
    return refs[0] if refs else None


# ---------- episodes ----------

def fetch_episodes(fetch: Optional[Callable[[str], str]] = None) -> dict[int, dict]:
    if fetch is None:
        import requests
        fetch = lambda url: requests.get(url, timeout=30).text  # noqa: E731
    data = json.loads(fetch(EPISODES_URL))
    return {int(e["number"]): e for e in data}


# ---------- log ----------

def log_path(folder: Path) -> Path:
    return Path(folder) / LOG_NAME


def load_log(folder: Path) -> dict[str, Short]:
    p = log_path(folder)
    if not p.exists():
        return {}
    raw = json.loads(p.read_text())
    return {k: Short(**v) for k, v in raw.items()}


def redact(text) -> str:
    """state/ is committed to a public repo: never store or print tokens, even inside error text."""
    text = re.sub(r"(access_token=)[^&\s'\"]+", r"\1[token]", str(text))
    text = re.sub(r"EAA[A-Za-z0-9]{20,}", "[token]", text)
    text = re.sub(r"1//[A-Za-z0-9_\-]{20,}", "[token]", text)
    return re.sub(r"ya29\.[A-Za-z0-9_\-.]{20,}", "[token]", text)


def _set_error(s: "Short", prefix: str, msg: Optional[str]) -> None:
    """Keep one current error per step: replace the old one, or clear it on success."""
    s.errors = [e for e in s.errors if not e.startswith(prefix + ":")]
    if msg:
        s.errors.append(f"{prefix}: {msg}")


def save_log(folder: Path, log: dict[str, Short]) -> None:
    for v in log.values():
        v.errors = [redact(e) for e in v.errors]
    p = log_path(folder)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: asdict(v) for k, v in log.items()}, indent=2))
    tmp.replace(p)


# ---------- planning ----------

def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def at(day: date, platform: str) -> str:
    hh, mm = map(int, POST_TIMES[platform][DAYS[day.weekday()]].split(":"))
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ).isoformat()


def plan(folder: Path, start: date, episodes: dict[int, dict], now: Optional[datetime] = None,
         names: Optional[list[str]] = None):
    """Add new files to the log, one per day from start. Returns (new, skipped).

    Files come from `names` (cloud: the Drive folder listing) or, if None, from the videos in folder.
    """
    folder = Path(folder)
    now = now or datetime.now(timezone.utc)
    log = load_log(folder)
    if names is None:
        names = [p.name for p in folder.iterdir() if p.is_file()]
    files = sorted(
        (Path(n) for n in names if Path(n).suffix.lower() in VIDEO_EXT and not Path(n).name.startswith(".")),
        key=lambda p: natural_key(p.name),
    )
    parsed, skipped = [], []
    for p in files:
        if p.name in log:
            continue
        try:
            ep, kind, hook = parse_name(p.name)
        except ValueError as e:
            skipped.append(str(e))
            continue
        parsed.append((ep, natural_key(p.name), p.name, kind, hook))
    parsed.sort()
    taken = {s.day for s in log.values()}
    day, new = start, []
    for ep, _, name, kind, hook in parsed:
        while day.isoformat() in taken:
            day += timedelta(days=1)
        info = episodes.get(ep)
        scripture = first_scripture(info)
        vid = info.get("youtubeId") if info else None
        title = build_title(hook, kind, scripture)
        desc = build_description(ep, kind)
        s = Short(
            file=name, episode=ep, kind=kind, hook=hook, day=day.isoformat(),
            youtube_at=at(day, "youtube"), meta_at=at(day, "meta"),
            title=title, description=desc, meta_caption=f"{title}\n{desc}",
            scripture=scripture, episode_video_id=vid,
            episode_url=f"https://www.youtube.com/watch?v={vid}" if vid else None,
        )
        if not info:
            s.errors.append(f"Episode {ep} not found on the site; title has no scripture and Related video needs a manual pick")
        elif kind == "E" and not scripture:
            s.errors.append(f"Episode {ep} has no scripture listed on the site")
        if datetime.fromisoformat(s.youtube_at) <= now + timedelta(minutes=30):
            s.errors.append("Post time is less than 30 minutes away; pick a later start date")
        log[name] = s
        taken.add(s.day)
        new.append(s)
        day += timedelta(days=1)
    save_log(folder, log)
    return new, skipped


# ---------- YouTube ----------

def youtube_body(s: Short) -> dict:
    publish_utc = datetime.fromisoformat(s.youtube_at).astimezone(timezone.utc)
    return {
        "snippet": {
            "title": s.title,
            "description": s.description,
            "tags": YT_TAGS[s.kind],
            "categoryId": YT_CATEGORY[s.kind],
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
        },
    }


def find_playlist(service, title: str = PLAYLIST_TITLE) -> str:
    token = None
    while True:
        r = service.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute()
        for p in r.get("items", []):
            if p["snippet"]["title"].strip().lower() == title.lower():
                return p["id"]
        token = r.get("nextPageToken")
        if not token:
            raise RuntimeError(f"No playlist named '{title}' on this channel")


def youtube_run(folder: Path, service, media_factory=None, echo=print,
                path_for: Optional[Callable[[str], str]] = None) -> dict[str, Short]:
    """Upload every logged Short without a YouTube ID, then add each to the playlist."""
    if media_factory is None:
        from googleapiclient.http import MediaFileUpload
        media_factory = lambda path: MediaFileUpload(path, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/*")  # noqa: E731
    folder = Path(folder)
    path_for = path_for or (lambda name: str(folder / name))
    log = load_log(folder)
    playlist_id = None
    for name, s in sorted(log.items(), key=lambda kv: kv[1].day):
        s.errors = [e for e in s.errors if not e.startswith("youtube:")]
        try:
            if not s.youtube_video_id:
                if datetime.fromisoformat(s.youtube_at) <= datetime.now(timezone.utc) + timedelta(minutes=15):
                    raise RuntimeError("YouTube time already passed; re-plan this file")
                echo(f"YouTube upload: {name}")
                req = service.videos().insert(
                    part="snippet,status", body=youtube_body(s),
                    media_body=media_factory(path_for(name)), notifySubscribers=True)
                resp = None
                while resp is None:
                    _, resp = req.next_chunk(num_retries=5)
                s.youtube_video_id = resp["id"]
                save_log(folder, log)
            if s.youtube_video_id and not s.playlist_done:
                playlist_id = playlist_id or find_playlist(service)
                service.playlistItems().insert(part="snippet", body={"snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": s.youtube_video_id}}}).execute()
                s.playlist_done = True
                save_log(folder, log)
        except Exception as e:  # keep going; the log shows what failed
            s.errors.append(f"youtube: {e}")
            save_log(folder, log)
            echo(f"  FAILED {name}: {redact(e)}")
    return log


# ---------- Meta (Facebook Page Reels + Instagram Reels) ----------

GRAPH = "https://graph.facebook.com/v23.0"
FB_MAX_AHEAD = timedelta(days=28)   # schedule FB only within this window
IG_LEAD = timedelta(minutes=10)     # start IG upload this long before post time
IG_GIVE_UP = timedelta(hours=6)     # don't post IG more than this late


class MetaClient:
    """Thin Graph API wrapper. `http` must offer get/post like requests."""

    def __init__(self, page_id: str, page_token: str, ig_user_id: str, http=None, sleep=None):
        import time
        if http is None:
            import requests as http  # noqa: N812
        self.page_id, self.token, self.ig = page_id, page_token, ig_user_id
        self.http, self.sleep = http, sleep or time.sleep

    def _check(self, r):
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            raise RuntimeError(f"Meta API: {data.get('error', r.text)}")
        return data

    def _rupload(self, url: str, path: str):
        import os
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            return self._check(self.http.post(url, data=f, timeout=900, headers={
                "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(size)}))

    def fb_schedule(self, path: str, caption: str, title: str, when: datetime) -> str:
        start = self._check(self.http.post(f"{GRAPH}/{self.page_id}/video_reels", timeout=60,
                                           data={"upload_phase": "start", "access_token": self.token}))
        vid = start["video_id"]
        self._rupload(start["upload_url"], path)
        self._check(self.http.post(f"{GRAPH}/{self.page_id}/video_reels", timeout=120, data={
            "upload_phase": "finish", "video_id": vid, "access_token": self.token,
            "video_state": "SCHEDULED", "scheduled_publish_time": int(when.timestamp()),
            "title": title, "description": caption}))
        return vid

    def fb_photo_post(self, image_path: str, message: str, when: datetime) -> str:
        """Scheduled Page feed post with one photo."""
        with open(image_path, "rb") as f:
            photo = self._check(self.http.post(f"{GRAPH}/{self.page_id}/photos", timeout=120, files={"source": f},
                                               data={"published": "false", "temporary": "true",
                                                     "access_token": self.token}))
        post = self._check(self.http.post(f"{GRAPH}/{self.page_id}/feed", timeout=60, data={
            "message": message, "attached_media": json.dumps([{"media_fbid": photo["id"]}]),
            "published": "false", "scheduled_publish_time": int(when.timestamp()),
            "access_token": self.token}))
        return post["id"]

    def fb_photos_post(self, image_paths: list[str], message: str, when: datetime) -> str:
        """Scheduled Page feed post with several photos (Facebook's version of a carousel)."""
        ids = []
        for path in image_paths:
            with open(path, "rb") as f:
                ids.append(self._check(self.http.post(
                    f"{GRAPH}/{self.page_id}/photos", timeout=120, files={"source": f},
                    data={"published": "false", "temporary": "true", "access_token": self.token}))["id"])
        post = self._check(self.http.post(f"{GRAPH}/{self.page_id}/feed", timeout=60, data={
            "message": message, "attached_media": json.dumps([{"media_fbid": i} for i in ids]),
            "published": "false", "scheduled_publish_time": int(when.timestamp()),
            "access_token": self.token}))
        return post["id"]

    def _ig_wait(self, cid: str) -> None:
        for _ in range(60):
            st = self._check(self.http.get(f"{GRAPH}/{cid}", timeout=60,
                                           params={"fields": "status_code", "access_token": self.token}))
            if st.get("status_code") == "FINISHED":
                return
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram processing failed: {st}")
            self.sleep(5)
        raise RuntimeError("Instagram processing timed out")

    def ig_carousel(self, image_urls: list[str], caption: str, when: datetime, now=None) -> str:
        """Publish an Instagram carousel at WHEN. Images are fetched by Instagram from public JPEG URLs."""
        children = []
        for url in image_urls:
            c = self._check(self.http.post(f"{GRAPH}/{self.ig}/media", timeout=60, data={
                "image_url": url, "is_carousel_item": "true", "access_token": self.token}))
            self._ig_wait(c["id"])
            children.append(c["id"])
        parent = self._check(self.http.post(f"{GRAPH}/{self.ig}/media", timeout=60, data={
            "media_type": "CAROUSEL", "children": ",".join(children), "caption": caption,
            "access_token": self.token}))
        self._ig_wait(parent["id"])
        now = now or (lambda: datetime.now(timezone.utc))
        wait = (when - now()).total_seconds()
        if wait > 0:
            self.sleep(wait)
        pub = self._check(self.http.post(f"{GRAPH}/{self.ig}/media_publish", timeout=60,
                                         data={"creation_id": parent["id"], "access_token": self.token}))
        return pub["id"]

    def delete_post(self, post_id: str) -> None:
        self._check(self.http.delete(f"{GRAPH}/{post_id}", timeout=60, params={"access_token": self.token}))

    def ig_publish(self, path: str, caption: str, when: datetime, now=None) -> str:
        cont = self._check(self.http.post(f"{GRAPH}/{self.ig}/media", timeout=60, data={
            "media_type": "REELS", "upload_type": "resumable", "caption": caption,
            "share_to_feed": "true", "access_token": self.token}))
        self._rupload(cont["uri"], path)
        for _ in range(90):
            st = self._check(self.http.get(f"{GRAPH}/{cont['id']}", timeout=60,
                                           params={"fields": "status_code,status", "access_token": self.token}))
            if st.get("status_code") == "FINISHED":
                break
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram processing failed: {st}")
            self.sleep(10)
        else:
            raise RuntimeError("Instagram processing timed out")
        now = now or (lambda: datetime.now(timezone.utc))
        wait = (when - now()).total_seconds()
        if wait > 0:
            self.sleep(wait)
        pub = self._check(self.http.post(f"{GRAPH}/{self.ig}/media_publish", timeout=60,
                                         data={"creation_id": cont["id"], "access_token": self.token}))
        return pub["id"]


def ig_reencode(path: str) -> str:
    """Instagram-safe copy of a video: H.264 + AAC, 1080 wide max, 30 fps, faststart. Returns its path."""
    src = Path(path)
    out = src.with_name(f"ig-{src.stem}.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
        "-vf", "scale='min(1080,iw)':-2,fps=30,format=yuv420p",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "20",
        "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(out),
    ], check=True, capture_output=True)
    return str(out)


_default_ig_reencode = ig_reencode


def meta_run(folder: Path, client, now: Optional[datetime] = None, echo=print,
             path_for: Optional[Callable[[str], str]] = None,
             ig_reencode: Optional[Callable[[str], str]] = None) -> dict[str, Short]:
    """Schedule Facebook reels within range; publish Instagram reels that are due. Safe to run often.

    path_for(name) returns a local path to the video; it is only called when a file is needed
    (cloud: downloads from Drive on demand).
    """
    folder = Path(folder)
    path_for = path_for or (lambda name: str(folder / name))
    now = now or datetime.now(timezone.utc)
    reencode = ig_reencode or _default_ig_reencode
    log = load_log(folder)
    for name, s in sorted(log.items(), key=lambda kv: kv[1].day):
        when = datetime.fromisoformat(s.meta_at)
        if not s.fb_post_id and not s.fb_missed:
            if when - now < timedelta(minutes=15):
                s.fb_missed = True
                s.errors.append("facebook: post time passed before upload")
            elif when - now < FB_MAX_AHEAD:
                try:
                    echo(f"Facebook schedule: {name}")
                    s.fb_post_id = client.fb_schedule(path_for(name), s.meta_caption, s.title, when)
                    _set_error(s, "facebook", None)
                except Exception as e:
                    _set_error(s, "facebook", e)
                    echo(f"  FAILED {name}: {redact(e)}")
            save_log(folder, log)
        if not s.ig_post_id and not s.ig_missed:
            if now - when > IG_GIVE_UP:
                s.ig_missed = True
                s.errors.append("instagram: missed post time by more than 6 hours")
            elif when - now <= IG_LEAD:
                try:
                    echo(f"Instagram publish: {name}")
                    try:
                        s.ig_post_id = client.ig_publish(path_for(name), s.meta_caption, when)
                    except Exception as e:  # Meta rejects some camera files; retry once re-encoded
                        if "ProcessingFailedError" not in str(e):
                            raise
                        echo(f"  Instagram rejected the file, re-encoding: {name}")
                        s.ig_post_id = client.ig_publish(reencode(path_for(name)), s.meta_caption, when)
                    _set_error(s, "instagram", None)
                except Exception as e:
                    _set_error(s, "instagram", e)
                    echo(f"  FAILED {name}: {redact(e)}")
            save_log(folder, log)
        if s.fb_post_id and s.ig_post_id:
            s.meta_done = True
            save_log(folder, log)
    return log


# ---------- marking and finishing ----------

def mark(folder: Path, file: str, step: str) -> Short:
    if step not in ("related", "meta"):
        raise ValueError("step must be 'related' or 'meta'")
    log = load_log(folder)
    if file not in log:
        raise KeyError(f"{file} is not in the upload log")
    setattr(log[file], f"{step}_done", True)
    save_log(folder, log)
    return log[file]


def finish(folder: Path) -> list[str]:
    """Move fully posted files into Posted. Returns the moved names."""
    folder = Path(folder)
    log = load_log(folder)
    dest = folder / POSTED_DIR
    dest.mkdir(exist_ok=True)
    moved = []
    for name, s in log.items():
        src = folder / name
        if s.done() and src.exists():
            target = dest / name
            if target.exists():
                target = dest / f"{Path(name).stem} ({s.day}){Path(name).suffix}"
            shutil.move(str(src), str(target))
            moved.append(name)
    return moved


def summary(log: dict[str, Short]) -> list[dict]:
    rows = []
    for s in sorted(log.values(), key=lambda x: x.day):
        rows.append({
            "file": s.file, "day": s.day, "title": s.title,
            "youtube_at": s.youtube_at, "meta_at": s.meta_at,
            "youtube": s.youtube_video_id, "playlist": s.playlist_done,
            "related": s.related_done, "related_to": s.episode_url,
            "meta": s.meta_done, "facebook": s.fb_post_id, "instagram": s.ig_post_id,
            "meta_caption": s.meta_caption,
            "errors": s.errors,
        })
    return rows
