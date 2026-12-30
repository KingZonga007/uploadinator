"""`uploadinator shorts ...` commands. Output is JSON so Claude can read it."""
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import click

from uploadinator import shorts as S

DEFAULT_FOLDER = "/Volumes/MUSIC/Shorts"
YT_SCOPES = ["https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/youtube.force-ssl"]


def _out(obj) -> None:
    click.echo(json.dumps(obj, indent=2))


def _youtube_service(env_path):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from uploadinator.config import load_config

    cfg = load_config(env_path).youtube
    if cfg is None:
        sys.exit("YouTube credentials missing in .env. Run: uploadinator shorts auth")
    creds = Credentials(
        token=None, refresh_token=cfg.refresh_token, client_id=cfg.client_id,
        client_secret=cfg.client_secret, token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


@click.group()
def shorts() -> None:
    """Daily Shorts to YouTube, Facebook and Instagram."""


@shorts.command()
@click.option("--client-secret", default="client_secret.json", show_default=True)
@click.option("--env", "env_path", default=".env", show_default=True)
def auth(client_secret, env_path):
    """One-time Google sign-in with full YouTube access. Pick the WCR channel."""
    from dotenv import set_key
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(client_secret, YT_SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    set_key(env_path, "YOUTUBE_REFRESH_TOKEN", creds.refresh_token)
    data = json.load(open(client_secret))
    inner = data.get("installed") or data.get("web")
    set_key(env_path, "YOUTUBE_CLIENT_ID", inner["client_id"])
    set_key(env_path, "YOUTUBE_CLIENT_SECRET", inner["client_secret"])
    ch = _youtube_service(env_path).channels().list(part="snippet", mine=True).execute()
    _out({"authorized_channel": [c["snippet"]["title"] for c in ch.get("items", [])]})


@shorts.command()
@click.option("--folder", default=DEFAULT_FOLDER, show_default=True)
@click.option("--start", required=True, help="Day 1, YYYY-MM-DD")
def plan(folder, start):
    """Add new files in FOLDER to the upload log, one per day from START."""
    new, skipped = S.plan(Path(folder), date.fromisoformat(start), S.fetch_episodes())
    _out({"new": [S.summary({s.file: s})[0] for s in new], "skipped": skipped})


@shorts.command()
@click.option("--folder", default=DEFAULT_FOLDER, show_default=True)
@click.option("--env", "env_path", default=".env", show_default=True)
def youtube(folder, env_path):
    """Upload, schedule and playlist every logged Short not yet on YouTube."""
    log = S.youtube_run(Path(folder), _youtube_service(env_path), echo=lambda m: click.echo(m, err=True))
    _out(S.summary(log))


@shorts.command()
@click.option("--folder", default=DEFAULT_FOLDER, show_default=True)
@click.option("--file", "file_name", required=True)
@click.option("--step", type=click.Choice(["related", "meta"]), required=True)
def mark(folder, file_name, step):
    """Record that the Related video or the Meta post is done for FILE."""
    s = S.mark(Path(folder), file_name, step)
    _out(S.summary({s.file: s})[0])


@shorts.command()
@click.option("--folder", default=DEFAULT_FOLDER, show_default=True)
def status(folder):
    """Show the upload log."""
    _out(S.summary(S.load_log(Path(folder))))


@shorts.command()
@click.option("--folder", default=DEFAULT_FOLDER, show_default=True)
def finish(folder):
    """Move fully posted files into Posted."""
    _out({"moved": S.finish(Path(folder))})


GRAPH = S.GRAPH
WCR_PAGE_ID = "100588697998261"


def clean_token(raw: str) -> str:
    """Strip whitespace and collapse a token pasted several times into one."""
    t = "".join(raw.split())
    for n in range(2, 6):
        if len(t) % n == 0 and t == t[: len(t) // n] * n:
            return t[: len(t) // n]
    return t


def redact(text: str, token: str) -> str:
    import re
    if len(token) > 20:
        text = text.replace(token, "[token]")
    return re.sub(r"EAA[A-Za-z0-9]{20,}", "[token]", text)


@shorts.command("meta-setup")
@click.option("--env", "env_path", default=".env", show_default=True)
def meta_setup(env_path):
    """Paste a Graph API Explorer user token (hidden). Saves a never-expiring Page token."""
    import requests
    from dotenv import set_key

    raw = click.prompt("Paste the token ONCE, then press Return (it stays hidden)", hide_input=True)
    user_token = clean_token(raw)
    pages = requests.get(f"{GRAPH}/me/accounts", timeout=30, params={
        "access_token": user_token,
        "fields": "id,name,access_token,instagram_business_account{id,username}"}).json()
    if "error" in pages:
        sys.exit(f"Meta error: {redact(pages['error'].get('message', ''), user_token)}")
    data = pages.get("data", [])
    page = next((p for p in data if "west coast revival" in p["name"].lower()), None)
    if not page:
        # Business-portfolio Pages can be missing from /me/accounts; ask for the Page directly.
        page = requests.get(f"{GRAPH}/{WCR_PAGE_ID}", timeout=30, params={
            "access_token": user_token,
            "fields": "id,name,access_token,instagram_business_account{id,username}"}).json()
        if "error" in page or not page.get("access_token"):
            err = redact(str(page.get("error", {}).get("message", "no page token returned")), user_token)
            sys.exit(f"Could not get the West Coast Revival page token: {err}")
    ig = page.get("instagram_business_account") or {}
    set_key(env_path, "META_PAGE_ID", page["id"])
    set_key(env_path, "META_PAGE_TOKEN", page["access_token"])
    set_key(env_path, "META_IG_USER_ID", ig.get("id", ""))
    dbg = requests.get(f"{GRAPH}/debug_token", timeout=30, params={
        "input_token": page["access_token"], "access_token": page["access_token"]}).json().get("data", {})
    _out({"page": page["name"], "instagram": ig.get("username"),
          "token_expires": dbg.get("expires_at", "unknown") or "never",
          "scopes": dbg.get("scopes")})


def _meta_client(env_path):
    import os
    from dotenv import load_dotenv
    load_dotenv(env_path)
    need = ("META_PAGE_ID", "META_PAGE_TOKEN", "META_IG_USER_ID")
    if not all(os.getenv(k) for k in need):
        sys.exit("Meta not set up. Run: uploadinator shorts meta-setup")
    from uploadinator.meta_engage import resolve_page_token
    token = resolve_page_token(os.environ["META_PAGE_ID"], os.environ["META_PAGE_TOKEN"])
    return S.MetaClient(os.environ["META_PAGE_ID"], token, os.environ["META_IG_USER_ID"])


@shorts.command()
@click.option("--folder", default=DEFAULT_FOLDER, show_default=True)
@click.option("--env", "env_path", default=".env", show_default=True)
def meta(folder, env_path):
    """Schedule Facebook reels and publish Instagram reels that are due."""
    log = S.meta_run(Path(folder), _meta_client(env_path), echo=lambda m: click.echo(m, err=True))
    _out(S.summary(log))


@shorts.command()
@click.option("--env", "env_path", default=".env", show_default=True)
@click.option("--dry-run", is_flag=True, help="Show replies without posting")
def comments(env_path, dry_run):
    """Auto-reply to new YouTube comments from comment_matrix.json."""
    from uploadinator import comments as C
    folder = Path(env_path).resolve().parent
    st = C.run(folder, _youtube_service(env_path), C.load_matrix(folder / C.MATRIX_NAME),
               dry_run=dry_run, echo=lambda m: click.echo(m, err=True))
    _out({"to_heart": len(st["to_heart"]), "flagged": len(st["flagged"]), "last_run": st["last_run"]})


@shorts.command()
@click.option("--env", "env_path", default=".env", show_default=True)
def devos(env_path):
    """Schedule Morning Devotional written posts on Facebook (Mon/Fri 11am AZ)."""
    from uploadinator import devo_posts as D
    from uploadinator.devo_card import render
    client = _meta_client(env_path)
    folder = Path(env_path).resolve().parent
    st = D.run(folder, client.fb_photo_post, render, echo=lambda m: click.echo(m, err=True))
    _out({"scheduled_total": len(st["posts"]), "start": st["start"]})


@shorts.command("devos-reset")
@click.option("--env", "env_path", default=".env", show_default=True)
def devos_reset(env_path):
    """Delete future scheduled devotional posts, then schedule them again with current cards."""
    from uploadinator import devo_posts as D
    from uploadinator.devo_card import render
    client = _meta_client(env_path)
    folder = Path(env_path).resolve().parent
    removed = D.reset_future(folder, client.delete_post, echo=lambda m: click.echo(m, err=True))
    st = D.run(folder, client.fb_photo_post, render, echo=lambda m: click.echo(m, err=True))
    _out({"removed": removed, "scheduled_total": len(st["posts"])})


# ---------- cloud (GitHub Actions) ----------

def _env_youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    import os
    creds = Credentials(token=None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
                        client_id=os.environ["YOUTUBE_CLIENT_ID"], client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                        token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _env_meta():
    import os
    need = ("META_PAGE_ID", "META_PAGE_TOKEN", "META_IG_USER_ID")
    if not all(os.getenv(k) for k in need):
        return None
    from uploadinator.meta_engage import resolve_page_token
    token = resolve_page_token(os.environ["META_PAGE_ID"], os.environ["META_PAGE_TOKEN"])
    return S.MetaClient(os.environ["META_PAGE_ID"], token, os.environ["META_IG_USER_ID"])


def _env_drive():
    import os
    from uploadinator.cloud import Drive, settings
    folder = os.getenv("DRIVE_SHORTS_FOLDER_ID") or settings().get("drive_folder_id")
    if not os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON") or not folder:
        return None
    return Drive(folder)


@click.group()
def cloud() -> None:
    """Shorts, comments and devotional posts, run from GitHub Actions (state in state/)."""


@cloud.command("upload")
@click.option("--start", required=True, help="Day 1, YYYY-MM-DD")
def cloud_upload(start):
    """Plan new files in the Drive folder (one per day from START) and upload them to YouTube."""
    from uploadinator import cloud as C
    drive = _env_drive()
    if drive is None:
        sys.exit("Drive is not configured (GOOGLE_SERVICE_ACCOUNT_JSON, DRIVE_SHORTS_FOLDER_ID)")
    r = C.upload(date.fromisoformat(start), drive, _env_youtube(), S.fetch_episodes())
    _out(r)
    if any(row["errors"] for row in r["log"] if row["file"] in r["new"]):
        sys.exit(1)


def _run_tick() -> dict:
    """One tick pass. Returns the report; report["errors"] non-empty means the run failed."""
    import os
    from uploadinator import cloud as C
    if not C.settings().get("enabled"):
        return {"skipped": "cloud runs are off (cloud.json enabled is false)", "errors": []}
    missing = [k for k in C.SECRETS if not os.getenv(k)]
    if missing:
        return {"errors": [f"missing secrets: {', '.join(missing)}"]}
    from uploadinator import comments as CM
    from uploadinator import devo_posts as D
    from uploadinator.devo_card import render
    meta = _env_meta()
    devos_fn = lambda: D.run(C.STATE, meta.fb_photo_post, render, echo=C.log)  # noqa: E731
    comments_fn = lambda yt: CM.run(C.STATE, yt, CM.load_matrix(C.STATE / CM.MATRIX_NAME), echo=C.log)  # noqa: E731
    report = C.tick(_env_drive(), meta, _env_youtube, devos_fn, comments_fn,
                    meta_comments_fn=(lambda: _meta_collect(meta)) if C.settings().get("meta_queue_file") else None,
                    aired_fn=C.aired)
    report["oneoff"] = _run_oneoff(meta, report["errors"])
    return report


def _run_oneoff(meta, errors: list) -> Optional[str]:
    """One-off Reels/carousels queued by "post" requests (state/oneoff-posts.json)."""
    from uploadinator import cloud as C
    from uploadinator import oneoff as O
    if meta is None or not O.load(C.STATE):
        return None
    try:
        before = {k: set(v["errors"]) for k, v in O.load(C.STATE).items()}
        after = O.run(C.STATE, meta, echo=C.log)
        for k, v in after.items():
            errors.extend(f"{k}: {e}" for e in v["errors"] if e not in before.get(k, set()))
        return "ok"
    except Exception as e:  # noqa: BLE001
        errors.append(f"oneoff: {C.redact(e)}")
        return "failed"


def _meta_collect(meta) -> dict:
    """Facebook/Instagram comments: like, hide spam, flag, queue (queue goes to private Drive file)."""
    from uploadinator import cloud as C
    from uploadinator import meta_engage as E
    file_id = C.settings()["meta_queue_file"]
    g = E.Graph(meta)
    ig_user = None
    try:
        ig_user = g.get(meta.ig, fields="username").get("username")
    except Exception:  # noqa: BLE001
        pass
    ig = meta.ig if C.settings().get("meta_instagram", True) else None  # off until the token has IG scopes
    return E.collect(C.STATE, g, meta.page_id, ig, echo=C.log, ig_username=ig_user,
                     previous=C.read_drive_json(file_id),
                     write_private=lambda data: C.write_drive_json(file_id, data))


@cloud.command("tick")
def cloud_tick():
    """Every 10 minutes: Meta scheduling and Instagram posts, devotional posts, comment replies, finish."""
    r = _run_tick()
    _out(r)
    if r["errors"]:
        sys.exit(1)


@cloud.command("mark")
@click.option("--file", "file_name", required=True)
@click.option("--step", type=click.Choice(["related", "meta"]), required=True)
def cloud_mark(file_name, step):
    """Record that the Related video (set in YouTube Studio) is done for FILE."""
    from uploadinator import cloud as C
    s = S.mark(C.STATE, file_name, step)
    _out(S.summary({s.file: s})[0])


@cloud.command("request")
@click.argument("path")
def cloud_request(path):
    """Run a request file committed by Claude (requests/*.json), write the result next to it."""
    import io
    import contextlib
    from pathlib import Path as P
    from uploadinator import cloud as C
    buf = io.StringIO()
    ok, req = True, None
    try:
        req = json.loads(P(path).read_text())
        with contextlib.redirect_stdout(buf):
            cmd = req.get("command")
            if cmd == "upload" and not C.settings().get("enabled"):
                raise RuntimeError("cloud runs are off (cloud.json enabled is false)")
            if cmd == "upload":
                drive = _env_drive()
                if drive is None:
                    raise RuntimeError("Drive is not configured")
                r = C.upload(date.fromisoformat(req["start"]), drive, _env_youtube(), S.fetch_episodes())
                ok = not any(row["errors"] for row in r["log"] if row["file"] in r["new"])
            elif cmd in ("mark-related", "mark-meta"):
                s = S.mark(C.STATE, req["file"], cmd.split("-")[1])
                r = S.summary({s.file: s})[0]
            elif cmd == "analytics":
                if not req.get("drive_file"):
                    raise ValueError("analytics needs drive_file: its data is private and never goes in this repo")
                data = C.analytics(*C.analytics_services())
                C.write_drive_json(req["drive_file"], data)
                r = {"written_to_drive": req["drive_file"], "ga4_ranges": data["ga4_ranges"],
                     "rows": {k: len(v) for k, v in data["ga4"].items()} |
                             {"sc_" + k: len(data["search_console"][k]) for k in ("queries", "pages")}}
            elif cmd == "meta-collect":
                meta = _env_meta()
                if meta is None or not C.settings().get("meta_queue_file"):
                    raise RuntimeError("Meta or cloud.json meta_queue_file is not configured")
                r = _meta_collect(meta)
                ok = not r.get("errors")
            elif cmd == "meta-reply":
                from uploadinator import meta_engage as E
                meta = _env_meta()
                if meta is None:
                    raise RuntimeError("Meta is not configured")
                r = E.reply(C.STATE, E.Graph(meta), meta.page_id, req.get("replies", []), echo=C.log,
                            ig_id=meta.ig)
                if req.get("done"):
                    E.flag_done(C.STATE, req["done"])
                    r["marked_done"] = len(req["done"])
                ok = not r["errors"]
                req = {"command": cmd, "replies": len(req.get("replies", []))}  # keep reply text out of results
            elif cmd == "meta-check":
                from uploadinator import meta_engage as E
                meta = _env_meta()
                if meta is None:
                    raise RuntimeError("Meta is not configured")
                r = E.check(E.Graph(meta), meta.page_id, meta.ig, req.get("comments", []))
                ok = not r["errors"]
            elif cmd == "meta-hide":
                from uploadinator import meta_engage as E
                r = E.hide(C.STATE, E.Graph(_env_meta()), req.get("comments", []))
                ok = not r["errors"]
            elif cmd == "meta-insights":
                from uploadinator import meta_engage as E
                from uploadinator import meta_insights as MI
                if not req.get("drive_file"):
                    raise ValueError("meta-insights needs drive_file: its data is private")
                meta = _env_meta()
                data = MI.report(E.Graph(meta), meta.page_id, meta.ig)
                C.write_drive_json(req["drive_file"], data)
                r = {"written_to_drive": req["drive_file"], "fb_posts": len(data["facebook"]["posts"]),
                     "fb_reels": len(data["facebook"]["reels"]),
                     "ig_media": len((data["instagram"] or {}).get("media", [])),
                     "metric_errors": len(data["errors"])}
            elif cmd == "meta-token":
                from uploadinator import meta_engage as E
                info = E.token_info(E.Graph(_env_meta()))
                info["missing"] = [s for s in E.NEEDED_SCOPES if s not in info["scopes"]]
                info["missing_optional"] = [s for s in E.OPTIONAL_SCOPES if s not in info["scopes"]]
                r = info
            elif cmd == "transcript":
                r = C.transcript(_env_youtube(), req["video"])
            elif cmd == "post":
                from uploadinator import oneoff as O
                r = O.add(C.STATE, req)
                req = {"command": cmd, "id": req.get("id"), "kind": req.get("kind"), "when": req.get("when")}
            elif cmd == "tick":
                r = _run_tick()
                ok = not r["errors"]
            elif cmd == "status":
                r = S.summary(S.load_log(C.STATE))
            elif cmd == "check":
                r = C.check(_env_drive(), _env_youtube, _env_meta())
                ok = all(v.get("ok") for v in r.values())
            else:
                raise ValueError(f"unknown command {cmd!r}")
    except Exception as e:  # noqa: BLE001
        ok, r = False, {"error": C.redact(e)}
    result = {"request": req, "ok": ok, "result": r, "log": C.redact(buf.getvalue()).splitlines()[-60:],
              "finished_at": datetime.now(timezone.utc).isoformat()}
    out = P("requests") / "results" / (P(path).stem + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    text = C.redact(json.dumps(result, indent=2))
    out.write_text(text)
    P(path).unlink()
    click.echo(text)
    if not ok:
        sys.exit(1)


@cloud.command("status")
def cloud_status():
    """Show the upload log."""
    from uploadinator import cloud as C
    _out(S.summary(S.load_log(C.STATE)))
