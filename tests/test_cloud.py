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


class FakeInsert:
    def __init__(self, vid):
        self.vid = vid

    def next_chunk(self):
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
