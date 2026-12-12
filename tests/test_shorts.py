import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from uploadinator import shorts as S

EPISODES = {
    134: {"number": 134, "youtubeId": "oiTighdFvOA", "scripture": ["Psalm 122:1"]},
    136: {"number": 136, "youtubeId": "D3CdRXmYUUc", "scripture": ["John 14:1-6", "Psalm 1"]},
}
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def make(folder: Path, *names):
    for n in names:
        (folder / n).write_bytes(b"x")


# ---------- names and text ----------

@pytest.mark.parametrize("name,expected", [
    ("134E God is good.mp4", (134, "E", "God is good")),
    ("134W Better is one day.mp4", (134, "W", "Better is one day")),
    ("134 w Better is one day.MOV", (134, "W", "Better is one day")),
    ("7E Hi.mp4", (7, "E", "Hi")),
])
def test_parse_name_ok(name, expected):
    assert S.parse_name(name) == expected


@pytest.mark.parametrize("name", ["134 God is good.mp4", "134E.mp4", "Better is one day.mp4", "134Everything.mp4"])
def test_parse_name_rejects(name):
    with pytest.raises(ValueError):
        S.parse_name(name)


def test_titles():
    assert S.build_title("God is good", "E", "Psalm 122:1") == "God is good | Psalm 122:1 | West Coast Revival"
    assert S.build_title("Better is one day", "W", "Psalm 122:1") == "Better is one day | West Coast Revival"
    assert S.build_title("God is good", "E", None) == "God is good | West Coast Revival"
    long_hook = "a" * 70
    assert S.build_title(long_hook, "E", "1 Corinthians 15:51-58") == f"{long_hook} | West Coast Revival"
    assert len(S.build_title("b" * 120, "W", None)) == 100


def test_descriptions_have_five_hashtags():
    for kind in ("E", "W"):
        d = S.build_description(134, kind)
        assert d.startswith("Morning Devotional #134\n")
        assert d.count("#") - 1 == 5
        assert "#fyp" not in d


# ---------- planning ----------

def test_plan_one_per_day_in_episode_order(tmp_path):
    make(tmp_path, "136W You're the way.mp4", "134E God is good.mp4", "134W Better is one day.mp4", "notes.txt")
    (tmp_path / "Posted").mkdir()
    new, skipped = S.plan(tmp_path, date(2026, 12, 1), EPISODES, now=NOW)
    assert [s.file for s in new] == ["134E God is good.mp4", "134W Better is one day.mp4", "136W You're the way.mp4"]
    assert [s.day for s in new] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert skipped == []
    first = new[0]
    assert first.title == "God is good | Psalm 122:1 | West Coast Revival"
    assert first.meta_caption == f"{first.title}\n{first.description}"
    assert first.episode_url == "https://www.youtube.com/watch?v=oiTighdFvOA"
    assert first.youtube_at == "2026-12-01T18:00:00-07:00"   # Tuesday
    assert first.meta_at == "2026-12-01T12:00:00-07:00"
    assert first.errors == []


def test_plan_is_idempotent_and_skips_taken_days(tmp_path):
    make(tmp_path, "134E God is good.mp4")
    S.plan(tmp_path, date(2026, 12, 1), EPISODES, now=NOW)
    make(tmp_path, "136W You're the way.mp4")
    new, _ = S.plan(tmp_path, date(2026, 12, 1), EPISODES, now=NOW)
    assert [(s.file, s.day) for s in new] == [("136W You're the way.mp4", "2026-12-02")]
    assert len(S.load_log(tmp_path)) == 2


def test_plan_reports_bad_names_and_missing_episode(tmp_path):
    make(tmp_path, "134 Old style name.mp4", "999E Unknown.mp4")
    new, skipped = S.plan(tmp_path, date(2026, 12, 1), EPISODES, now=NOW)
    assert len(skipped) == 1 and "134 Old style name" in skipped[0]
    assert new[0].episode_url is None
    assert "not found" in new[0].errors[0]


def test_plan_flags_start_in_past(tmp_path):
    make(tmp_path, "134E God is good.mp4")
    new, _ = S.plan(tmp_path, date(2026, 11, 20), EPISODES, now=NOW)
    assert any("later start date" in e for e in new[0].errors)


# ---------- YouTube ----------

def test_youtube_body():
    s = S.Short(file="f", episode=134, kind="W", hook="h", day="2026-12-01",
                youtube_at="2026-12-01T18:00:00-07:00", meta_at="", title="T", description="D",
                meta_caption="", scripture=None, episode_video_id=None, episode_url=None)
    b = S.youtube_body(s)
    assert b["status"] == {"privacyStatus": "private", "publishAt": "2026-12-02T01:00:00Z",
                           "selfDeclaredMadeForKids": False, "embeddable": True}
    assert b["snippet"]["categoryId"] == "10"
    assert b["snippet"]["title"] == "T"


def fake_service(video_ids):
    svc = MagicMock()
    req = MagicMock()
    req.next_chunk.side_effect = [(None, {"id": v}) for v in video_ids]
    svc.videos.return_value.insert.return_value = req
    svc.playlists.return_value.list.return_value.execute.return_value = {
        "items": [{"id": "PL1", "snippet": {"title": "Worship is Warfare Shorts"}}]}
    return svc


def test_youtube_run_uploads_once_and_adds_playlist(tmp_path):
    make(tmp_path, "134E God is good.mp4", "136W You're the way.mp4")
    S.plan(tmp_path, date(2030, 1, 1), EPISODES, now=NOW)
    svc = fake_service(["vid1", "vid2"])
    log = S.youtube_run(tmp_path, svc, media_factory=lambda p: p, echo=lambda m: None)
    assert [log[k].youtube_video_id for k in sorted(log)] == ["vid1", "vid2"]
    assert all(s.playlist_done for s in log.values())
    assert svc.playlistItems.return_value.insert.call_count == 2
    # second run does nothing
    svc2 = fake_service([])
    S.youtube_run(tmp_path, svc2, media_factory=lambda p: p, echo=lambda m: None)
    svc2.videos.return_value.insert.assert_not_called()


def test_youtube_run_records_failure_and_continues(tmp_path):
    make(tmp_path, "134E God is good.mp4", "136W You're the way.mp4")
    S.plan(tmp_path, date(2030, 1, 1), EPISODES, now=NOW)
    svc = fake_service([])
    req_bad, req_ok = MagicMock(), MagicMock()
    req_bad.next_chunk.side_effect = RuntimeError("quota")
    req_ok.next_chunk.return_value = (None, {"id": "vid2"})
    svc.videos.return_value.insert.side_effect = [req_bad, req_ok]
    log = S.youtube_run(tmp_path, svc, media_factory=lambda p: p, echo=lambda m: None)
    assert log["134E God is good.mp4"].youtube_video_id is None
    assert "quota" in log["134E God is good.mp4"].errors[0]
    assert log["136W You're the way.mp4"].youtube_video_id == "vid2"


# ---------- mark and finish ----------

def test_finish_moves_only_fully_done(tmp_path):
    make(tmp_path, "134E God is good.mp4", "136W You're the way.mp4")
    S.plan(tmp_path, date(2030, 1, 1), EPISODES, now=NOW)
    S.youtube_run(tmp_path, fake_service(["v1", "v2"]), media_factory=lambda p: p, echo=lambda m: None)
    S.mark(tmp_path, "134E God is good.mp4", "related")
    S.mark(tmp_path, "134E God is good.mp4", "meta")
    S.mark(tmp_path, "136W You're the way.mp4", "related")
    assert S.finish(tmp_path) == ["134E God is good.mp4"]
    assert (tmp_path / "Posted" / "134E God is good.mp4").exists()
    assert (tmp_path / "136W You're the way.mp4").exists()


def test_mark_unknown_file(tmp_path):
    with pytest.raises(KeyError):
        S.mark(tmp_path, "nope.mp4", "meta")


# ---------- Meta ----------

class FakeMeta:
    def __init__(self, fail_fb=False):
        self.fb, self.ig, self.fail_fb = [], [], fail_fb

    def fb_schedule(self, path, caption, title, when):
        if self.fail_fb:
            raise RuntimeError("boom")
        self.fb.append((Path(path).name, when))
        return f"fb{len(self.fb)}"

    def ig_publish(self, path, caption, when):
        self.ig.append((Path(path).name, when))
        return f"ig{len(self.ig)}"


def _planned(tmp_path, start=date(2026, 12, 5)):
    make(tmp_path, "134W Better is one day.mp4")
    S.plan(tmp_path, start, EPISODES, now=NOW)
    return "134W Better is one day.mp4"


def test_meta_schedules_fb_early_and_waits_on_ig(tmp_path):
    name = _planned(tmp_path)
    m = FakeMeta()
    log = S.meta_run(tmp_path, m, now=NOW, echo=lambda x: None)
    assert m.fb and not m.ig
    assert log[name].fb_post_id == "fb1" and not log[name].meta_done
    # 5 minutes before post time: IG goes out, FB not repeated
    when = datetime.fromisoformat(log[name].meta_at)
    log = S.meta_run(tmp_path, m, now=when - timedelta(minutes=5), echo=lambda x: None)
    assert len(m.fb) == 1 and len(m.ig) == 1
    assert log[name].meta_done
    # later runs do nothing
    S.meta_run(tmp_path, m, now=when + timedelta(minutes=5), echo=lambda x: None)
    assert len(m.fb) == 1 and len(m.ig) == 1


def test_meta_fb_waits_until_within_28_days(tmp_path):
    _planned(tmp_path, start=date(2027, 3, 1))
    m = FakeMeta()
    S.meta_run(tmp_path, m, now=NOW, echo=lambda x: None)
    assert m.fb == []


def test_meta_fb_failure_retries_next_run(tmp_path):
    name = _planned(tmp_path)
    log = S.meta_run(tmp_path, FakeMeta(fail_fb=True), now=NOW, echo=lambda x: None)
    assert log[name].fb_post_id is None and "boom" in log[name].errors[-1]
    m = FakeMeta()
    log = S.meta_run(tmp_path, m, now=NOW, echo=lambda x: None)
    assert log[name].fb_post_id == "fb1"


def test_meta_ig_gives_up_when_very_late(tmp_path):
    name = _planned(tmp_path)
    when = datetime.fromisoformat(S.load_log(tmp_path)[name].meta_at)
    m = FakeMeta()
    log = S.meta_run(tmp_path, m, now=when + timedelta(hours=7), echo=lambda x: None)
    assert m.ig == [] and log[name].ig_missed and log[name].fb_missed


def test_meta_client_flow():
    calls = []

    class R:
        def __init__(self, data, code=200):
            self._d, self.status_code, self.content = data, code, b"x"

        def json(self):
            return self._d

    class Http:
        def post(self, url, **kw):
            calls.append(("post", url, kw.get("data") if isinstance(kw.get("data"), dict) else "FILE"))
            if url.endswith("/video_reels") and kw["data"]["upload_phase"] == "start":
                return R({"video_id": "V1", "upload_url": "https://rupload/V1"})
            if url.endswith("/media"):
                return R({"id": "C1", "uri": "https://rupload/C1"})
            if url.endswith("/media_publish"):
                return R({"id": "M1"})
            return R({"success": True})

        def get(self, url, **kw):
            return R({"status_code": "FINISHED"})

    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(b"abc"); f.flush()
        c = S.MetaClient("P", "TOK", "IG", http=Http(), sleep=lambda s: None)
        when = datetime(2026, 12, 5, 17, 0, tzinfo=timezone.utc)
        assert c.fb_schedule(f.name, "cap", "title", when) == "V1"
        finish = calls[2][2]
        assert finish["video_state"] == "SCHEDULED" and finish["scheduled_publish_time"] == int(when.timestamp())
        assert c.ig_publish(f.name, "cap", when, now=lambda: when) == "M1"


def test_clean_token_and_redact():
    from uploadinator.shorts_cli import clean_token, redact
    t = "EAAabc123XYZ"
    assert clean_token(t * 3) == t
    assert clean_token(f"  {t}\n") == t
    assert "EAA" not in redact("Malformed access token EAAT8wxk0Ol8BTJ3WAFSatuG0EB8jz9P55", "x")


class RejectingMeta(FakeMeta):
    """Instagram rejects the original file (as Meta did for 157W and 158W) but takes a re-encoded copy."""

    def ig_publish(self, path, caption, when):
        if not Path(path).name.startswith("ig-"):
            raise RuntimeError('Meta API: {"debug_info":{"retriable":false,"type":"ProcessingFailedError",'
                               '"message":"Request processing failed"}}')
        return super().ig_publish(path, caption, when)


def test_meta_ig_retries_with_reencoded_copy_when_meta_rejects_file(tmp_path):
    name = _planned(tmp_path)
    when = datetime.fromisoformat(S.load_log(tmp_path)[name].meta_at)
    m = RejectingMeta()
    made = []

    def reencode(path):
        out = Path(path).with_name("ig-" + Path(path).name)
        out.write_bytes(b"y")
        made.append(out.name)
        return str(out)

    log = S.meta_run(tmp_path, m, now=when - timedelta(minutes=5), echo=lambda x: None, ig_reencode=reencode)
    assert made == ["ig-" + name]
    assert log[name].ig_post_id == "ig1"
    assert not [e for e in log[name].errors if e.startswith("instagram")]


def test_meta_ig_other_errors_do_not_reencode(tmp_path):
    name = _planned(tmp_path)
    when = datetime.fromisoformat(S.load_log(tmp_path)[name].meta_at)

    class Down(FakeMeta):
        def ig_publish(self, path, caption, when):
            raise RuntimeError("Meta API: rate limited")

    made = []
    log = S.meta_run(tmp_path, Down(), now=when - timedelta(minutes=5), echo=lambda x: None,
                     ig_reencode=lambda p: made.append(p) or p)
    assert made == [] and log[name].ig_post_id is None


def test_ig_reencode_runs_ffmpeg_to_instagram_spec(tmp_path, monkeypatch):
    src = tmp_path / "158W Song.mp4"
    src.write_bytes(b"x")
    seen = {}

    def fake_run(cmd, check, capture_output):
        seen["cmd"] = cmd
        Path(cmd[-1]).write_bytes(b"y")

    monkeypatch.setattr(S.subprocess, "run", fake_run)
    out = S.ig_reencode(str(src))
    cmd = seen["cmd"]
    assert cmd[0] == "ffmpeg" and str(src) in cmd and out == cmd[-1] and Path(out).exists()
    for flag in ("libx264", "aac", "+faststart", "yuv420p"):
        assert flag in cmd
    assert Path(out) != src
