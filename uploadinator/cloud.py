"""Cloud runner: the same Shorts, comment and devotional jobs that ran on Ryan's Mac, run by
GitHub Actions. Videos come from the "WCR Shorts" Google Drive folder; progress lives in state/
in this repo (committed by the workflow after each run).

  cloud upload --start YYYY-MM-DD   plan new Drive files (one per day from START), upload to YouTube
  cloud tick                        every 10 minutes: Facebook scheduling, Instagram posts that are
                                    due, devotional posts (hourly), comment replies (every 2 hours),
                                    aired status for the website (hourly, state/aired.json),
                                    and moving finished files to Drive's Posted folder
  cloud mark --file F --step related
  cloud status
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from uploadinator import shorts as S

STATE = Path(os.environ.get("UPLOADINATOR_STATE", "state"))
WORK = Path(os.environ.get("UPLOADINATOR_WORK", ".work"))
TIMERS = "timers.json"
DEVOS_EVERY = timedelta(hours=1)
COMMENTS_EVERY = timedelta(hours=2)
AIRED_EVERY = timedelta(hours=1)
AIRED_NAME = "aired.json"
POSTED = "Posted"
SECRETS = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN", "META_PAGE_ID",
           "META_PAGE_TOKEN", "META_IG_USER_ID", "GOOGLE_SERVICE_ACCOUNT_JSON")


def settings() -> dict:
    """cloud.json at the repo root: {"enabled": bool, "drive_folder_id": str}. The on/off switch."""
    p = Path(os.environ.get("UPLOADINATOR_SETTINGS", "cloud.json"))
    return json.loads(p.read_text()) if p.exists() else {}


redact = S.redact


def log(msg: str) -> None:
    print(redact(msg), flush=True)


# ---------- Google Drive (service account; the WCR Shorts folder is shared with it) ----------

class Drive:
    def __init__(self, folder_id: str, service=None):
        self.folder_id = folder_id
        if service is None:
            from google.oauth2 import service_account
            from googleapiclient.discovery import build
            info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
            creds = service_account.Credentials.from_service_account_info(
                info, scopes=["https://www.googleapis.com/auth/drive"])
            service = build("drive", "v3", credentials=creds, cache_discovery=False)
        self.svc = service
        self._posted_id: Optional[str] = None

    def _list(self, q: str) -> list[dict]:
        out, token = [], None
        while True:
            r = self.svc.files().list(q=q, fields="nextPageToken, files(id, name, size, mimeType)",
                                      pageSize=200, pageToken=token, supportsAllDrives=True,
                                      includeItemsFromAllDrives=True).execute()
            out.extend(r.get("files", []))
            token = r.get("nextPageToken")
            if not token:
                return out

    def videos(self) -> dict[str, str]:
        """{file name: file id} for videos directly in the folder (not in Posted)."""
        files = self._list(f"'{self.folder_id}' in parents and trashed = false "
                           "and mimeType != 'application/vnd.google-apps.folder'")
        return {f["name"]: f["id"] for f in files if Path(f["name"]).suffix.lower() in S.VIDEO_EXT}

    def posted_videos(self) -> dict[str, str]:
        """{file name: file id} for videos already in Posted."""
        files = self._list(f"'{self.posted_id()}' in parents and trashed = false "
                           "and mimeType != 'application/vnd.google-apps.folder'")
        return {f["name"]: f["id"] for f in files if Path(f["name"]).suffix.lower() in S.VIDEO_EXT}

    def posted_id(self) -> str:
        if self._posted_id:
            return self._posted_id
        found = self._list(f"'{self.folder_id}' in parents and trashed = false and name = '{POSTED}' "
                           "and mimeType = 'application/vnd.google-apps.folder'")
        if found:
            self._posted_id = found[0]["id"]
        else:
            self._posted_id = self.svc.files().create(body={
                "name": POSTED, "mimeType": "application/vnd.google-apps.folder",
                "parents": [self.folder_id]}, fields="id", supportsAllDrives=True).execute()["id"]
        return self._posted_id

    def download(self, file_id: str, dest: Path) -> Path:
        from googleapiclient.http import MediaIoBaseDownload
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = self.svc.files().get_media(fileId=file_id, supportsAllDrives=True)
        with open(dest, "wb") as fh:
            dl = MediaIoBaseDownload(fh, req, chunksize=16 * 1024 * 1024)
            done = False
            while not done:
                _, done = dl.next_chunk(num_retries=5)
        return dest

    def move_to_posted(self, file_id: str) -> None:
        self.svc.files().update(fileId=file_id, addParents=self.posted_id(), removeParents=self.folder_id,
                                fields="id", supportsAllDrives=True).execute()


def downloader(drive: Drive, listing: dict[str, str], work: Optional[Path] = None) -> Callable[[str], str]:
    """path_for(name): download the Drive file once per run, return its local path."""
    work = Path(work or WORK)

    def path_for(name: str) -> str:
        if name not in listing:
            raise FileNotFoundError(f"'{name}' is not in the WCR Shorts Drive folder")
        dest = work / name
        if not dest.exists():
            log(f"Downloading from Drive: {name}")
            drive.download(listing[name], dest)
        return str(dest)
    return path_for


# ---------- timers (hourly / two-hourly jobs inside the 10-minute tick) ----------

def _timers() -> dict:
    p = STATE / TIMERS
    return json.loads(p.read_text()) if p.exists() else {}


def due(name: str, every: timedelta, now: datetime) -> bool:
    last = _timers().get(name)
    return last is None or now - datetime.fromisoformat(last) >= every


def stamp(name: str, now: datetime) -> None:
    t = _timers()
    t[name] = now.isoformat()
    (STATE / TIMERS).write_text(json.dumps(t, indent=2))


# ---------- jobs ----------

def upload(start: date, drive: Drive, youtube, episodes: dict, now: Optional[datetime] = None) -> dict:
    """Ryan's "upload": plan every new Drive file from START, then upload and schedule on YouTube."""
    listing = drive.videos()
    new, skipped = S.plan(STATE, start, episodes, now=now, names=list(listing))
    for s in new:
        log(f"Planned {s.file}: {s.day} (YouTube {s.youtube_at[11:16]}, Facebook/Instagram {s.meta_at[11:16]} AZ)")
    for msg in skipped:
        log(f"Skipped: {msg}")
    path_for = downloader(drive, listing)
    try:
        result = S.youtube_run(STATE, youtube, echo=log, path_for=path_for)
    finally:
        shutil.rmtree(WORK, ignore_errors=True)  # runner disk is limited; big batches add up
    return {"new": [s.file for s in new], "skipped": skipped, "log": S.summary(result)}


def finish(drive: Drive) -> list[str]:
    """Move files whose YouTube, Related video, Facebook and Instagram steps are all done into Posted."""
    listing = drive.videos()
    moved = []
    for name, s in S.load_log(STATE).items():
        if s.done() and name in listing:
            drive.move_to_posted(listing[name])
            moved.append(name)
            log(f"Moved to Posted: {name}")
    return moved


def tick(drive: Optional[Drive], meta_client, youtube_factory: Callable, devos_fn: Callable,
         comments_fn: Callable, now: Optional[datetime] = None,
         meta_comments_fn: Optional[Callable] = None, aired_fn: Optional[Callable] = None) -> dict:
    """One scheduled pass. Each part runs independently so one failure doesn't block the rest."""
    now = now or datetime.now(timezone.utc)
    report = {"meta": None, "devos": None, "comments": None, "meta_comments": None, "aired": None,
              "finished": [], "errors": []}

    if S.load_log(STATE) and drive is not None and meta_client is not None:
        try:
            # A Short can reach Posted before Instagram's post time (moved by hand or on the Mac),
            # so Meta also looks in Posted. The main folder wins on a name clash.
            listing = {**drive.posted_videos(), **drive.videos()}
            before = {n: set(v.errors) for n, v in S.load_log(STATE).items()}
            after = S.meta_run(STATE, meta_client, now=now, echo=log, path_for=downloader(drive, listing))
            report["meta"] = "ok"
            for n, v in after.items():  # new problems fail the run once, so GitHub emails Ryan
                for e in v.errors:
                    if e not in before.get(n, set()):
                        report["errors"].append(f"{n}: {redact(e)}")
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"meta: {redact(e)}")

    if meta_client is not None and due("devos", DEVOS_EVERY, now):
        try:
            devos_fn()
            stamp("devos", now)
            report["devos"] = "ok"
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"devos: {redact(e)}")

    if due("comments", COMMENTS_EVERY, now):
        try:
            comments_fn(youtube_factory())
            stamp("comments", now)
            report["comments"] = "ok"
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"comments: {redact(e)}")

    if meta_client is not None and meta_comments_fn is not None and due("meta_comments", COMMENTS_EVERY, now):
        try:
            r = meta_comments_fn() or {}
            stamp("meta_comments", now)
            report["meta_comments"] = {k: v for k, v in r.items() if k != "errors"}
            report["errors"] += [f"meta comments: {redact(e)}" for e in r.get("errors", [])]
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"meta comments: {redact(e)}")

    if aired_fn is not None and due("aired", AIRED_EVERY, now):
        try:
            aired_fn(youtube_factory())
            stamp("aired", now)
            report["aired"] = "ok"
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"aired: {redact(e)}")

    if drive is not None:
        try:
            report["finished"] = finish(drive)
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"finish: {redact(e)}")

    for e in report["errors"]:
        log(f"ERROR {e}")
    return report


def aired(youtube, now: Optional[datetime] = None) -> dict:
    """Aired status of the channel's 50 newest uploads, written to state/aired.json.

    westcoastrevival.org reads this public file to tell aired episodes from scheduled
    livestreams (the channel feed lists those early). Only public fields are kept, in the
    shape of a YouTube Data API videos.list item, so the site checks it with the same code.
    """
    now = now or datetime.now(timezone.utc)
    ch = youtube.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    rows = youtube.playlistItems().list(part="contentDetails", playlistId=uploads,
                                        maxResults=50).execute().get("items", [])
    ids = [r["contentDetails"]["videoId"] for r in rows]
    items = {}
    if ids:
        for v in youtube.videos().list(part="snippet,liveStreamingDetails", id=",".join(ids),
                                       maxResults=50).execute().get("items", []):
            sn = v.get("snippet", {})
            item = {"snippet": {"liveBroadcastContent": sn.get("liveBroadcastContent"),
                                "publishedAt": sn.get("publishedAt")}}
            live = {k: v["liveStreamingDetails"][k] for k in
                    ("scheduledStartTime", "actualStartTime", "actualEndTime")
                    if k in v.get("liveStreamingDetails", {})}
            if live:
                item["liveStreamingDetails"] = live
            items[v["id"]] = item
    out = {"updated": now.isoformat(), "items": items}
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / AIRED_NAME).write_text(json.dumps(out, indent=2, sort_keys=True))
    return out


def transcript(youtube, video_id: str) -> dict:
    """English captions of one of WCR's own videos: a manual track if there is one, else auto."""
    tracks = youtube.captions().list(part="snippet", videoId=video_id).execute().get("items", [])
    en = [t for t in tracks if t["snippet"].get("language", "").startswith("en")]
    en.sort(key=lambda t: t["snippet"].get("trackKind") == "asr")  # manual first
    if not en:
        raise RuntimeError(f"no English captions on {video_id}")
    track = en[0]
    body = youtube.captions().download(id=track["id"], tfmt="srt").execute()
    body = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
    lines = []
    for block in re.split(r"\r?\n\r?\n", body.strip()):
        rows = block.splitlines()
        stamp = next((i for i, r in enumerate(rows) if "-->" in r), None)
        if stamp is None:
            continue
        h, m, rest = rows[stamp].split("-->")[0].strip().split(":")
        text = " ".join(r.strip() for r in rows[stamp + 1:] if r.strip())
        if text:
            lines.append({"t": int(h) * 3600 + int(m) * 60 + int(rest.split(",")[0]), "text": text})
    return {"video": video_id, "track": track["snippet"].get("trackKind", "standard"),
            "text": " ".join(l["text"] for l in lines), "lines": lines}


GA4_PROPERTY = "properties/563525086"
GOAL_EVENTS = ["chart_gate_view", "chart_signup", "sign_up", "generate_lead", "reminder_signup",
               "outbound_listen", "chart_download", "video_play"]
SC_SITE = "sc-domain:westcoastrevival.org"
READ_SCOPES = ["https://www.googleapis.com/auth/analytics.readonly",
               "https://www.googleapis.com/auth/webmasters.readonly"]


def analytics_services():
    """GA4 Data API and Search Console clients as the service account (read-only scopes)."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=READ_SCOPES)
    return (build("analyticsdata", "v1beta", credentials=creds, cache_discovery=False),
            build("searchconsole", "v1", credentials=creds, cache_discovery=False))


def _drive_svc():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/drive"])
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def read_drive_json(file_id: str) -> dict:
    """Read a JSON Drive file shared with the service account ({} if empty or not JSON)."""
    try:
        body = _drive_svc().files().get_media(fileId=file_id, supportsAllDrives=True).execute()
        return json.loads(body.decode("utf-8") if isinstance(body, bytes) else body)
    except Exception:  # noqa: BLE001
        return {}


def write_drive_json(file_id: str, data: dict) -> None:
    """Overwrite a Ryan-owned Drive file (shared with the service account) with JSON. Private data
    goes here, never into this public repo."""
    import io
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseUpload
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/drive"])
    svc = build("drive", "v3", credentials=creds, cache_discovery=False)
    media = MediaIoBaseUpload(io.BytesIO(json.dumps(data, indent=1).encode()), mimetype="application/json")
    svc.files().update(fileId=file_id, media_body=media, supportsAllDrives=True).execute()


def _ga_rows(resp: dict) -> list[dict]:
    dims = [h["name"] for h in resp.get("dimensionHeaders", [])]
    mets = [h["name"] for h in resp.get("metricHeaders", [])]
    out = []
    for row in resp.get("rows", []):
        d = {k: v["value"] for k, v in zip(dims, row.get("dimensionValues", []))}
        for k, v in zip(mets, row.get("metricValues", [])):
            d[k] = float(v["value"]) if "." in v["value"] else int(v["value"])
        out.append(d)
    return out


def analytics(ga, sc, today: Optional[date] = None) -> dict:
    """Weekly growth review data: GA4 last 7 days vs the 7 before (through yesterday), and
    Search Console's last 28 days of queries and pages. Read-only."""
    today = today or datetime.now(timezone.utc).date()
    end = today - timedelta(days=1)
    ranges = [{"startDate": (end - timedelta(days=6)).isoformat(), "endDate": end.isoformat(), "name": "last_7"},
              {"startDate": (end - timedelta(days=13)).isoformat(),
               "endDate": (end - timedelta(days=7)).isoformat(), "name": "prev_7"}]

    def report(dims, mets, filt=None, limit=50):
        body = {"dateRanges": ranges, "dimensions": [{"name": d} for d in dims],
                "metrics": [{"name": m} for m in mets], "limit": limit}
        if filt:
            body["dimensionFilter"] = filt
        return _ga_rows(ga.properties().runReport(property=GA4_PROPERTY, body=body).execute())

    cpc = {"filter": {"fieldName": "sessionSourceMedium", "stringFilter": {"value": "google / cpc"}}}
    # Goal events by eventCount: keyEvents only counts events marked as GA4 key events.
    goals = {"filter": {"fieldName": "eventName", "inListFilter": {"values": GOAL_EVENTS}}}
    ga4 = {
        "goal_events": report(["eventName"], ["eventCount"], goals),
        "goal_events_cpc": report(["eventName"], ["eventCount"], {"andGroup": {"expressions": [goals, cpc]}}),
        "sessions_by_source": report(["sessionSourceMedium"], ["sessions", "engagedSessions", "keyEvents"]),
        "key_events_by_event": report(["eventName"], ["keyEvents"]),
        "key_events_by_landing_page": report(["landingPage"], ["sessions", "keyEvents"]),
        "cpc_landing_pages": report(["landingPage"], ["sessions", "engagedSessions", "keyEvents"], cpc),
    }
    sc_range = {"startDate": (end - timedelta(days=27)).isoformat(), "endDate": end.isoformat()}

    def sc_query(dim):
        rows = sc.searchanalytics().query(siteUrl=SC_SITE, body={**sc_range, "dimensions": [dim],
                                                                 "rowLimit": 50}).execute().get("rows", [])
        return [{dim: r["keys"][0], "clicks": r["clicks"], "impressions": r["impressions"],
                 "ctr": r["ctr"], "position": r["position"]} for r in rows]
    return {"ga4_ranges": ranges, "ga4": ga4,
            "search_console": {**sc_range, "queries": sc_query("query"), "pages": sc_query("page")}}


def check(drive: Optional[Drive], youtube_factory: Callable, meta) -> dict:
    """Read-only: confirm each key works from the cloud. Changes nothing anywhere."""
    out = {}
    try:
        if drive is None:
            raise RuntimeError("Drive not configured")
        files = drive.videos()
        out["drive"] = {"ok": True, "videos": sorted(files), "posted_folder": bool(drive.posted_id())}
    except Exception as e:  # noqa: BLE001
        out["drive"] = {"ok": False, "error": redact(e)}
    try:
        ch = youtube_factory().channels().list(part="snippet", mine=True).execute()
        out["youtube"] = {"ok": True, "channel": [c["snippet"]["title"] for c in ch.get("items", [])]}
    except Exception as e:  # noqa: BLE001
        out["youtube"] = {"ok": False, "error": redact(e)}
    try:
        if meta is None:
            raise RuntimeError("Meta not configured")
        page = meta._check(meta.http.get(f"{S.GRAPH}/{meta.page_id}", timeout=30,
                                         params={"fields": "name", "access_token": meta.token}))
        ig = meta._check(meta.http.get(f"{S.GRAPH}/{meta.ig}", timeout=30,
                                       params={"fields": "username", "access_token": meta.token}))
        out["meta"] = {"ok": True, "page": page.get("name"), "instagram": ig.get("username")}
    except Exception as e:  # noqa: BLE001
        out["meta"] = {"ok": False, "error": redact(e)}
    return out
