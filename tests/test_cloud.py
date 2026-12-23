"""Cloud runner: same behavior as the Mac launchd job, with Drive as the file source."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from uploadinator import cloud as C
from uploadinator import shorts as S


class FakeDrive:
    def __init__(self, files):
        self.files = dict(files)          # name -> bytes
        self.ids = {n: f"id-{i}" for i, n in enumerate(files)}
        self.posted = []
        self.downloads = []
        self.folder_id = "root"

    def videos(self):
        return {n: self.ids[n] for n in self.files if n not in self.posted and n.endswith(".mp4")}

    def download(self, file_id, dest):
        name = next(n for n, i in self.ids.items() if i == file_id)
        self.downloads.append(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.files[name])
        return dest

    def move_to_posted(self, file_id):
        self.posted.append(next(n for n, i in self.ids.items() if i == file_id))

    def posted_videos(self):
        return {n: self.ids[n] for n in self.posted if n.endswith(".mp4")}


class FakeInsert:
    def __init__(self, vid):
        self.vid = vid

    def next_chunk(self, num_retries=0):
        return None, {"id": self.vid}


class FakeYouTube:
    def __init__(self):
        self.inserted = []

    def videos(self):
        yt = self

        class V:
            def insert(self, part, body, media_body, notifySubscribers):
                yt.inserted.append((body, media_body))
                return FakeInsert(f"yt{len(yt.inserted)}")
        return V()

    def playlists(self):
        class P:
            def list(self, **kw):
                class R:
                    def execute(self_inner):
                        return {"items": [{"id": "PL1", "snippet": {"title": S.PLAYLIST_TITLE}}]}
                return R()
        return P()

    def playlistItems(self):
        class PI:
            def insert(self, **kw):
                class R:
                    def execute(self_inner):
                        return {}
                return R()
        return PI()


class FakeMeta:
    def __init__(self):
        self.fb, self.ig = [], []

    def fb_schedule(self, path, caption, title, when):
        assert open(path, "rb").read(), "video must be a real downloaded file"
        self.fb.append((path, when))
        return f"fb{len(self.fb)}"

    def ig_publish(self, path, caption, when):
        assert open(path, "rb").read()
        self.ig.append((path, when))
        return f"ig{len(self.ig)}"


EPISODES = {134: {"number": 134, "scripture": ["Psalm 122:1"], "youtubeId": "EPVID"},
            135: {"number": 135, "scripture": ["John 1:1"], "youtubeId": "EPVID2"}}


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    st = tmp_path / "state"
    st.mkdir()
    monkeypatch.setattr(C, "STATE", st)
    monkeypatch.setattr(C, "WORK", tmp_path / "work")
    return st


def _upload(drive, start=date(2030, 1, 7), now=datetime(2030, 1, 1, tzinfo=timezone.utc)):
    yt = FakeYouTube()
    r = C.upload(start, drive, yt, EPISODES, now=now)
    return r, yt


def test_upload_plans_drive_files_one_per_day_and_schedules_youtube(monkeypatch):
    monkeypatch.setattr(S, "datetime", _FrozenDT(datetime(2030, 1, 1, tzinfo=timezone.utc)))
    drive = FakeDrive({"134W Better is one day.mp4": b"a", "135E God is good.mp4": b"b", "notes.txt": b"x"})
    r, yt = _upload(drive)
    assert r["new"] == ["134W Better is one day.mp4", "135E God is good.mp4"]
    log = S.load_log(C.STATE)
    assert [log[n].day for n in r["new"]] == ["2030-01-07", "2030-01-08"]
    assert log["135E God is good.mp4"].title == "God is good | John 1:1 | West Coast Revival"
    assert len(yt.inserted) == 2 and all(s.youtube_video_id and s.playlist_done for s in log.values())
    assert yt.inserted[0][0]["status"]["privacyStatus"] == "private"


def test_upload_is_safe_to_rerun_and_skips_bad_names(monkeypatch):
    monkeypatch.setattr(S, "datetime", _FrozenDT(datetime(2030, 1, 1, tzinfo=timezone.utc)))
    drive = FakeDrive({"134W Better is one day.mp4": b"a", "Better.mp4": b"c"})
    r1, yt1 = _upload(drive)
    r2, yt2 = _upload(drive)
    assert r2["new"] == [] and len(yt2.inserted) == 0
    assert any("must look like" in m for m in r1["skipped"])


def _seed(now, offset_meta, fb=None, ig=None, related=True):
    when = (now + offset_meta).astimezone(S.TZ)
    s = S.Short(file="134W Better is one day.mp4", episode=134, kind="W", hook="Better is one day",
                day=when.date().isoformat(), youtube_at=when.isoformat(), meta_at=when.isoformat(),
                title="t", description="d", meta_caption="c", scripture=None, episode_video_id=None,
                episode_url=None, youtube_video_id="yt1", playlist_done=True, related_done=related,
                fb_post_id=fb, ig_post_id=ig)
    S.save_log(C.STATE, {s.file: s})


def _tick(drive, meta, now, devos=None, comments=None):
    calls = {"devos": 0, "comments": 0}

    def d():
        calls["devos"] += 1
        if devos:
            devos()

    def c(yt):
        calls["comments"] += 1
        if comments:
            comments()
    r = C.tick(drive, meta, lambda: "yt", d, c, now=now)
    return r, calls


def test_tick_schedules_facebook_ahead_without_downloading_until_needed():
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    drive = FakeDrive({"134W Better is one day.mp4": b"v"})
    meta = FakeMeta()
    _seed(now, timedelta(days=40))  # beyond Facebook's 28-day window
    _tick(drive, meta, now)
    assert meta.fb == [] and drive.downloads == []
    _seed(now, timedelta(days=5))
    _tick(drive, meta, now)
    assert len(meta.fb) == 1 and drive.downloads == ["134W Better is one day.mp4"]
    assert meta.ig == []  # Instagram waits for its post time


def test_tick_publishes_instagram_at_post_time_then_finishes():
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    drive = FakeDrive({"134W Better is one day.mp4": b"v"})
    meta = FakeMeta()
    _seed(now, timedelta(minutes=5), fb="fb-existing")
    r, _ = _tick(drive, meta, now)
    assert len(meta.ig) == 1 and meta.fb == []
    log = S.load_log(C.STATE)["134W Better is one day.mp4"]
    assert log.meta_done and log.done()
    assert r["finished"] == ["134W Better is one day.mp4"] and drive.posted == ["134W Better is one day.mp4"]


def test_finish_waits_for_related_video():
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    drive = FakeDrive({"134W Better is one day.mp4": b"v"})
    _seed(now, timedelta(minutes=5), fb="fb1", ig="ig1", related=False)
    r, _ = _tick(drive, FakeMeta(), now)
    assert r["finished"] == [] and drive.posted == []


def test_devos_hourly_and_comments_every_two_hours():
    t0 = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    meta = FakeMeta()
    _, c1 = _tick(None, meta, t0)
    _, c2 = _tick(None, meta, t0 + timedelta(minutes=50))
    _, c3 = _tick(None, meta, t0 + timedelta(minutes=61))
    _, c4 = _tick(None, meta, t0 + timedelta(minutes=121))
    assert (c1["devos"], c2["devos"], c3["devos"], c4["devos"]) == (1, 0, 1, 1)
    assert (c1["comments"], c2["comments"], c3["comments"], c4["comments"]) == (1, 0, 0, 1)


def test_a_failing_part_does_not_block_the_others_and_is_retried():
    t0 = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)

    def boom():
        raise RuntimeError("Meta API: token EAA" + "x" * 40 + " expired")
    r, calls = _tick(None, FakeMeta(), t0, devos=boom)
    assert calls["comments"] == 1
    assert r["errors"] and "EAA" not in r["errors"][0] and "[token]" in r["errors"][0]
    _, again = _tick(None, FakeMeta(), t0 + timedelta(minutes=10))
    assert again["devos"] == 1  # not stamped after a failure, so it retries next tick


def test_missing_drive_file_is_reported_on_the_short_not_crashing():
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    drive = FakeDrive({})
    _seed(now, timedelta(days=5))
    r, _ = _tick(drive, FakeMeta(), now)
    s = S.load_log(C.STATE)["134W Better is one day.mp4"]
    assert any("not in the WCR Shorts Drive folder" in e for e in s.errors)


def test_instagram_still_publishes_when_the_file_was_moved_to_posted_early():
    # Dec 2026: Shorts were moved into Posted after Facebook was scheduled, so every
    # Instagram publish failed with "not in the WCR Shorts Drive folder".
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    drive = FakeDrive({"134W Better is one day.mp4": b"v"})
    drive.posted.append("134W Better is one day.mp4")
    meta = FakeMeta()
    _seed(now, timedelta(minutes=5), fb="fb-existing")
    r, _ = _tick(drive, meta, now)
    assert len(meta.ig) == 1
    s = S.load_log(C.STATE)["134W Better is one day.mp4"]
    assert s.ig_post_id and s.meta_done
    assert not any("not in the WCR Shorts Drive folder" in e for e in s.errors)
    assert r["finished"] == []  # already in Posted; nothing to move


def test_redact_covers_meta_and_google_tokens():
    s = C.redact("EAA" + "A" * 30 + " and 1//" + "b" * 30 + " and ya29." + "c" * 30)
    assert "EAA" not in s and "1//" not in s and "ya29." not in s


class _FrozenDT(datetime):
    """Lets S.youtube_run's 'time already passed' check use a fixed now."""
    def __new__(cls, fixed):
        obj = datetime.__new__(cls, fixed.year, fixed.month, fixed.day, fixed.hour, fixed.minute, tzinfo=fixed.tzinfo)
        obj._fixed = fixed
        return obj

    def now(self, tz=None):
        return self._fixed

    def __call__(self, *a, **k):
        return datetime(*a, **k)

    def fromisoformat(self, s):
        return datetime.fromisoformat(s)


# ---------- request files and the on/off switch (CLI) ----------

def test_request_mark_related_and_status_write_results(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from uploadinator.cli import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(C, "STATE", tmp_path / "state")
    (tmp_path / "state").mkdir(exist_ok=True)
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    _seed(now, timedelta(days=3), related=False)
    (tmp_path / "requests").mkdir()
    req = tmp_path / "requests" / "20300101-1200-mark-related.json"
    req.write_text(json.dumps({"command": "mark-related", "file": "134W Better is one day.mp4"}))
    r = CliRunner().invoke(main, ["cloud", "request", str(req)])
    assert r.exit_code == 0, r.output
    assert not req.exists()
    res = json.loads((tmp_path / "requests" / "results" / req.name).read_text())
    assert res["ok"] and res["result"]["related"] is True
    assert S.load_log(C.STATE)["134W Better is one day.mp4"].related_done

    bad = tmp_path / "requests" / "x.json"
    bad.write_text(json.dumps({"command": "nope"}))
    r = CliRunner().invoke(main, ["cloud", "request", str(bad)])
    assert r.exit_code == 1
    assert not json.loads((tmp_path / "requests" / "results" / "x.json").read_text())["ok"]


def test_tick_does_nothing_while_switched_off(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from uploadinator.cli import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "x")
    (tmp_path / "cloud.json").write_text(json.dumps({"enabled": False}))
    r = CliRunner().invoke(main, ["cloud", "tick"])
    assert r.exit_code == 0 and "skipped" in r.output


# ---------- QA fixes (Nov 28): each test reproduces a finding before the fix ----------

LEAK = "Max retries exceeded with url: /v23.0/123?fields=status_code&access_token=EAA" + "Z" * 40


class FailingMeta(FakeMeta):
    def fb_schedule(self, path, caption, title, when):
        raise ConnectionError(LEAK)


def test_redact_hides_any_access_token_query_value():
    s = C.redact("url?fields=x&access_token=abc123secret&b=2")
    assert "abc123secret" not in s and "access_token=[token]" in s


def test_meta_errors_never_reach_committed_state_with_a_token():
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    _seed(now, timedelta(days=5))
    _tick(FakeDrive({"134W Better is one day.mp4": b"v"}), FailingMeta(), now)
    raw = (C.STATE / S.LOG_NAME).read_text()
    assert "EAA" not in raw and "facebook:" in raw


def test_repeated_failure_is_logged_once_and_reported_as_a_tick_error():
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    _seed(now, timedelta(days=5))
    drive = FakeDrive({"134W Better is one day.mp4": b"v"})
    r1, _ = _tick(drive, FailingMeta(), now)
    r2, _ = _tick(drive, FailingMeta(), now + timedelta(minutes=10))
    s = S.load_log(C.STATE)["134W Better is one day.mp4"]
    assert len([e for e in s.errors if e.startswith("facebook:")]) == 1
    assert any("134W" in e and "facebook" in e for e in r1["errors"])  # tick exits 1, GitHub emails
    # success later clears the stale error
    _tick(drive, FakeMeta(), now + timedelta(minutes=20))
    s = S.load_log(C.STATE)["134W Better is one day.mp4"]
    assert s.fb_post_id and not [e for e in s.errors if e.startswith("facebook:")]


def test_youtube_upload_retries_transient_chunk_errors(monkeypatch):
    seen = {}
    orig = FakeInsert.next_chunk

    def next_chunk(self, num_retries=0):
        seen["retries"] = num_retries
        return orig(self, num_retries)
    monkeypatch.setattr(FakeInsert, "next_chunk", next_chunk)
    _upload(FakeDrive({"134W Better is one day.mp4": b"v"}))
    assert seen["retries"] >= 3


def test_upload_cleans_downloaded_files():
    _upload(FakeDrive({"134W Better is one day.mp4": b"v"}))
    assert not any(C.WORK.glob("*.mp4")) if C.WORK.exists() else True


def _cli(tmp_path, monkeypatch, enabled=True):
    from click.testing import CliRunner
    from uploadinator.cli import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(C, "STATE", tmp_path / "state")
    (tmp_path / "state").mkdir(exist_ok=True)
    (tmp_path / "cloud.json").write_text(json.dumps({"enabled": enabled}))
    (tmp_path / "requests").mkdir(exist_ok=True)
    return CliRunner(), main


def test_malformed_request_still_writes_a_result_and_clears(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    bad = tmp_path / "requests" / "broken.json"
    bad.write_text("{not json")
    r = runner.invoke(main, ["cloud", "request", str(bad)])
    assert r.exit_code == 1 and not bad.exists()
    assert not json.loads((tmp_path / "requests" / "results" / "broken.json").read_text())["ok"]


def test_request_mark_meta_lets_a_missed_post_finish(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    _seed(now, timedelta(days=3))
    req = tmp_path / "requests" / "m.json"
    req.write_text(json.dumps({"command": "mark-meta", "file": "134W Better is one day.mp4"}))
    r = runner.invoke(main, ["cloud", "request", str(req)])
    assert r.exit_code == 0, r.output
    assert S.load_log(C.STATE)["134W Better is one day.mp4"].meta_done


def test_upload_request_refused_while_switched_off(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch, enabled=False)
    req = tmp_path / "requests" / "u.json"
    req.write_text(json.dumps({"command": "upload", "start": "2030-01-07"}))
    r = runner.invoke(main, ["cloud", "request", str(req)])
    assert r.exit_code == 1
    res = json.loads((tmp_path / "requests" / "results" / "u.json").read_text())
    assert "off" in res["result"]["error"]


def test_request_result_file_is_redacted(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    _seed(now, timedelta(days=3))
    log = S.load_log(C.STATE)
    log["134W Better is one day.mp4"].errors.append("facebook: access_token=EAA" + "Q" * 40)
    p = C.STATE / S.LOG_NAME
    p.write_text(json.dumps({k: S.asdict(v) for k, v in log.items()}))  # bypass save_log on purpose
    req = tmp_path / "requests" / "s.json"
    req.write_text(json.dumps({"command": "status"}))
    runner.invoke(main, ["cloud", "request", str(req)])
    assert "EAA" not in (tmp_path / "requests" / "results" / "s.json").read_text()


def test_tick_fails_loudly_when_enabled_but_secrets_missing(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    for k in ("YOUTUBE_REFRESH_TOKEN", "META_PAGE_TOKEN", "GOOGLE_SERVICE_ACCOUNT_JSON"):
        monkeypatch.delenv(k, raising=False)
    r = runner.invoke(main, ["cloud", "tick"])
    assert r.exit_code == 1 and "YOUTUBE_REFRESH_TOKEN" in r.output


def test_tick_request_runs_a_tick_and_records_the_report(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    for k in C.SECRETS:
        monkeypatch.delenv(k, raising=False)
    req = tmp_path / "requests" / "t.json"
    req.write_text(json.dumps({"command": "tick"}))
    r = runner.invoke(main, ["cloud", "request", str(req)])
    assert r.exit_code == 1
    res = json.loads((tmp_path / "requests" / "results" / "t.json").read_text())
    assert "missing secrets" in json.dumps(res["result"])


# ---------- transcripts from YouTube captions (devotional drafts without the browser) ----------

class FakeCaptions:
    def __init__(self, tracks, body):
        self.tracks, self.body, self.downloaded = tracks, body, []

    def list(self, part, videoId):
        outer = self

        class R:
            def execute(self_inner):
                return {"items": outer.tracks}
        return R()

    def download(self, id, tfmt):
        self.downloaded.append((id, tfmt))
        outer = self

        class R:
            def execute(self_inner):
                return outer.body
        return R()


class CaptionYouTube:
    def __init__(self, caps):
        self.caps = caps

    def captions(self):
        return self.caps


SRT = (b"1\n00:00:01,000 --> 00:00:04,000\nGood morning, welcome\n\n"
       b"2\n00:00:04,500 --> 00:00:07,000\nto the morning devotional.\n\n"
       b"3\n00:01:05,000 --> 00:01:08,000\nLet's sing.\n")


def test_transcript_prefers_a_manual_english_track_and_returns_timed_text():
    caps = FakeCaptions([
        {"id": "asr1", "snippet": {"language": "en", "trackKind": "asr"}},
        {"id": "man1", "snippet": {"language": "en", "trackKind": "standard"}},
    ], SRT)
    r = C.transcript(CaptionYouTube(caps), "VID")
    assert caps.downloaded == [("man1", "srt")]
    assert r["track"] == "standard" and r["video"] == "VID"
    assert r["text"] == "Good morning, welcome to the morning devotional. Let's sing."
    assert r["lines"][2] == {"t": 65, "text": "Let's sing."}


def test_transcript_falls_back_to_auto_captions_and_reports_none():
    caps = FakeCaptions([{"id": "asr1", "snippet": {"language": "en", "trackKind": "asr"}}], SRT)
    assert C.transcript(CaptionYouTube(caps), "VID")["track"] == "asr"
    with pytest.raises(RuntimeError, match="no English captions"):
        C.transcript(CaptionYouTube(FakeCaptions([], b"")), "VID")


# ---------- analytics for the weekly growth review (GA4 + Search Console, read-only) ----------

class FakeGA:
    def __init__(self):
        self.bodies = []

    def properties(self):
        outer = self

        class P:
            def runReport(self, property, body):
                outer.bodies.append((property, body))

                class R:
                    def execute(self_inner):
                        return {"dimensionHeaders": [{"name": d["name"]} for d in body["dimensions"]],
                                "metricHeaders": [{"name": m["name"]} for m in body["metrics"]],
                                "rows": [{"dimensionValues": [{"value": "google / cpc"}] +
                                          ([{"value": "date_range_0"}] if len(body["dateRanges"]) > 1 else []),
                                          "metricValues": [{"value": "12"}] * len(body["metrics"])}]}
                return R()
        return P()


class FakeSC:
    def __init__(self):
        self.calls = []

    def searchanalytics(self):
        outer = self

        class S:
            def query(self, siteUrl, body):
                outer.calls.append((siteUrl, body))

                class R:
                    def execute(self_inner):
                        return {"rows": [{"keys": ["behold our god chords"], "clicks": 3, "impressions": 40,
                                          "ctr": 0.075, "position": 4.2}]}
                return R()
        return S()


def test_analytics_pulls_ga4_week_over_week_and_search_console_28_days():
    ga, sc = FakeGA(), FakeSC()
    r = C.analytics(ga, sc, today=date(2026, 11, 30))
    prop, body = ga.bodies[0]
    assert prop == "properties/563525086"
    assert body["dateRanges"] == [{"startDate": "2026-11-23", "endDate": "2026-11-29", "name": "last_7"},
                                  {"startDate": "2026-11-16", "endDate": "2026-11-22", "name": "prev_7"}]
    assert set(r["ga4"]) == {"sessions_by_source", "key_events_by_event", "key_events_by_landing_page",
                             "cpc_landing_pages", "goal_events", "goal_events_cpc"}
    row = r["ga4"]["sessions_by_source"][0]
    assert row["sessionSourceMedium"] == "google / cpc" and row["sessions"] == 12
    site, q = sc.calls[0]
    assert site == "sc-domain:westcoastrevival.org"
    assert q["startDate"] == "2026-11-02" and q["endDate"] == "2026-11-29"
    assert r["search_console"]["queries"][0] == {"query": "behold our god chords", "clicks": 3,
                                                 "impressions": 40, "ctr": 0.075, "position": 4.2}
    assert "pages" in r["search_console"]


def test_analytics_counts_goal_events_even_when_they_are_not_key_events():
    """The review reports email signups (chart_gate_view -> chart_signup, sign_up, generate_lead)
    and listen clicks. keyEvents only counts GA4 key events, so the goal events need eventCount."""
    ga, sc = FakeGA(), FakeSC()
    C.analytics(ga, sc, today=date(2026, 12, 11))
    goal = [b for _, b in ga.bodies if b["metrics"] == [{"name": "eventCount"}]]
    assert len(goal) == 2
    names = set(goal[0]["dimensionFilter"]["filter"]["inListFilter"]["values"])
    assert {"chart_gate_view", "chart_signup", "sign_up", "generate_lead", "reminder_signup",
            "outbound_listen", "chart_download"} <= names
    cpc = goal[1]["dimensionFilter"]["andGroup"]["expressions"]
    assert {"fieldName": "sessionSourceMedium", "stringFilter": {"value": "google / cpc"}} in [e["filter"] for e in cpc]


def test_analytics_request_writes_data_to_drive_only_never_to_the_public_repo(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    written = {}
    monkeypatch.setattr(C, "analytics_services", lambda: (FakeGA(), FakeSC()))
    monkeypatch.setattr(C, "write_drive_json", lambda file_id, data: written.update({file_id: data}))
    req = tmp_path / "requests" / "a.json"
    req.write_text(json.dumps({"command": "analytics", "drive_file": "FILEID"}))
    r = runner.invoke(main, ["cloud", "request", str(req)])
    assert r.exit_code == 0, r.output
    assert written["FILEID"]["search_console"]["queries"]
    text = (tmp_path / "requests" / "results" / "a.json").read_text()
    assert "behold our god chords" not in text and "google / cpc" not in text
    assert "behold" not in r.output
    assert json.loads(text)["result"]["written_to_drive"] == "FILEID"


def test_analytics_request_without_a_drive_file_is_refused(tmp_path, monkeypatch):
    runner, main = _cli(tmp_path, monkeypatch)
    req = tmp_path / "requests" / "b.json"
    req.write_text(json.dumps({"command": "analytics"}))
    r = runner.invoke(main, ["cloud", "request", str(req)])
    assert r.exit_code == 1 and "drive_file" in (tmp_path / "requests" / "results" / "b.json").read_text()


def test_meta_comments_every_two_hours_and_errors_reported():
    t0 = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    calls = []

    def mc():
        calls.append(1)
        return {"liked": 1, "errors": ["like c1: boom"]}
    r1 = C.tick(None, FakeMeta(), lambda: "yt", lambda: None, lambda yt: None, now=t0, meta_comments_fn=mc)
    C.tick(None, FakeMeta(), lambda: "yt", lambda: None, lambda yt: None, now=t0 + timedelta(minutes=60),
           meta_comments_fn=mc)
    C.tick(None, FakeMeta(), lambda: "yt", lambda: None, lambda yt: None, now=t0 + timedelta(minutes=121),
           meta_comments_fn=mc)
    assert len(calls) == 2
    assert r1["meta_comments"] == {"liked": 1} and r1["errors"] == ["meta comments: like c1: boom"]


# ---------- aired status for westcoastrevival.org (state/aired.json) ----------

class AiredYouTube:
    """Fake YouTube client: uploads playlist with one aired stream, one scheduled stream, one upload."""

    def __init__(self):
        self.calls = []

    def _req(self, name, result, **kw):
        self.calls.append((name, kw))

        class R:
            def execute(self_inner):
                return result
        return R()

    def channels(self):
        outer = self

        class X:
            def list(self, **kw):
                return outer._req("channels", {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]}, **kw)
        return X()

    def playlistItems(self):
        outer = self

        class X:
            def list(self, **kw):
                return outer._req("playlistItems", {"items": [{"contentDetails": {"videoId": v}} for v in ("AIR", "SCH", "UPL")]}, **kw)
        return X()

    def videos(self):
        outer = self

        class X:
            def list(self, **kw):
                return outer._req("videos", {"items": [
                    {"id": "AIR", "snippet": {"title": "Go and Tell", "liveBroadcastContent": "none", "publishedAt": "2030-01-01T13:00:00Z"},
                     "liveStreamingDetails": {"scheduledStartTime": "2030-01-01T13:30:00Z", "actualStartTime": "2030-01-01T13:31:00Z",
                                              "actualEndTime": "2030-01-01T14:10:00Z", "concurrentViewers": "4"}},
                    {"id": "SCH", "snippet": {"title": "Next", "liveBroadcastContent": "upcoming", "publishedAt": "2030-01-01T15:00:00Z"},
                     "liveStreamingDetails": {"scheduledStartTime": "2030-01-03T13:30:00Z"}},
                    {"id": "UPL", "snippet": {"title": "Short", "liveBroadcastContent": "none", "publishedAt": "2030-01-02T01:00:00Z"}},
                ]}, **kw)
        return X()


def test_aired_writes_public_status_of_newest_uploads():
    now = datetime(2030, 1, 2, 12, tzinfo=timezone.utc)
    yt = AiredYouTube()
    out = C.aired(yt, now=now)
    saved = json.loads((C.STATE / C.AIRED_NAME).read_text())
    assert saved == out and saved["updated"] == now.isoformat()
    assert saved["items"]["AIR"] == {"snippet": {"liveBroadcastContent": "none", "publishedAt": "2030-01-01T13:00:00Z"},
                                     "liveStreamingDetails": {"scheduledStartTime": "2030-01-01T13:30:00Z",
                                                              "actualStartTime": "2030-01-01T13:31:00Z",
                                                              "actualEndTime": "2030-01-01T14:10:00Z"}}
    assert saved["items"]["SCH"]["snippet"]["liveBroadcastContent"] == "upcoming"
    assert "liveStreamingDetails" not in saved["items"]["UPL"]
    assert "title" not in json.dumps(saved)  # only the fields the site needs
    assert ("videos", {"part": "snippet,liveStreamingDetails", "id": "AIR,SCH,UPL", "maxResults": 50}) in yt.calls


def test_tick_refreshes_aired_status_hourly_and_reports_failures():
    t0 = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
    runs = []
    r1 = C.tick(None, None, lambda: "yt", lambda: None, lambda yt: None, now=t0, aired_fn=runs.append)
    C.tick(None, None, lambda: "yt", lambda: None, lambda yt: None, now=t0 + timedelta(minutes=30), aired_fn=runs.append)
    C.tick(None, None, lambda: "yt", lambda: None, lambda yt: None, now=t0 + timedelta(minutes=61), aired_fn=runs.append)
    assert runs == ["yt", "yt"] and r1["aired"] == "ok"

    def boom(yt):
        raise RuntimeError("quota")
    r = C.tick(None, None, lambda: "yt", lambda: None, lambda yt: None, now=t0 + timedelta(hours=3), aired_fn=boom)
    assert r["aired"] is None and r["errors"] == ["aired: quota"]
