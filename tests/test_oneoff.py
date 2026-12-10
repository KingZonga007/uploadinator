"""One-off Reel / carousel posts queued by "post" requests."""
from datetime import datetime, timedelta, timezone

import pytest

from uploadinator import oneoff as O
from uploadinator import shorts as S

NOW = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
WHEN = "2026-12-10T11:30:00-07:00"


class FakeClient:
    def __init__(self):
        self.calls = []

    def fb_schedule(self, path, caption, title, when):
        self.calls.append(("fb_reel", path, when)); return "FBR"

    def fb_photos_post(self, paths, caption, when):
        self.calls.append(("fb_photos", tuple(paths), when)); return "FBP"

    def ig_publish(self, path, caption, when):
        self.calls.append(("ig_reel", path)); return "IGR"

    def ig_carousel(self, urls, caption, when):
        self.calls.append(("ig_carousel", tuple(urls))); return "IGC"


@pytest.fixture
def repo(tmp_path):
    m = tmp_path / "media" / "w"
    m.mkdir(parents=True)
    for n in ("r.mp4", "1.jpg", "2.jpg", "x.png"):
        (m / n).write_bytes(b"x")
    return tmp_path


def test_reel_schedules_fb_now_and_publishes_ig_only_when_due(repo):
    st = repo / "state"
    O.add(st, {"id": "a", "kind": "reel", "when": WHEN, "media": ["media/w/r.mp4"], "caption": "c"}, repo, now=NOW)
    c = FakeClient()
    O.run(st, c, now=NOW, repo=repo)
    assert [x[0] for x in c.calls] == ["fb_reel"]
    when = datetime.fromisoformat(WHEN)
    O.run(st, c, now=when - timedelta(minutes=5), repo=repo)
    assert [x[0] for x in c.calls] == ["fb_reel", "ig_reel"]
    O.run(st, c, now=when, repo=repo)
    assert len(c.calls) == 2
    p = O.load(st)["a"]
    assert (p["fb_id"], p["ig_id"]) == ("FBR", "IGR")


def test_carousel_uses_raw_urls_for_instagram(repo):
    st = repo / "state"
    O.add(st, {"id": "b", "kind": "carousel", "when": WHEN, "media": ["media/w/1.jpg", "media/w/2.jpg"]}, repo, now=NOW)
    c = FakeClient()
    O.run(st, c, now=datetime.fromisoformat(WHEN) - timedelta(minutes=13), repo=repo)
    O.run(st, c, now=datetime.fromisoformat(WHEN) - timedelta(minutes=2), repo=repo)
    assert c.calls[0][0] == "fb_photos"
    assert c.calls[1] == ("ig_carousel", (O.RAW_BASE + "media/w/1.jpg", O.RAW_BASE + "media/w/2.jpg"))


@pytest.mark.parametrize("req, msg", [
    ({"kind": "carousel", "media": ["media/w/1.jpg", "media/w/x.png"]}, "jpg"),
    ({"kind": "carousel", "media": ["media/w/1.jpg"]}, "2 to 10"),
    ({"kind": "reel", "media": ["media/w/nope.mp4"]}, "not in repo"),
    ({"kind": "reel", "media": ["media/w/r.mp4"], "when": "2026-12-01T10:00:00-07:00"}, "past"),
])
def test_add_rejects_bad_requests(repo, req, msg):
    full = {"id": "z", "when": WHEN, **req}
    with pytest.raises((ValueError, FileNotFoundError), match=msg):
        O.add(repo / "state", full, repo, now=NOW)


def test_failures_are_recorded_and_retried(repo):
    st = repo / "state"
    O.add(st, {"id": "a", "kind": "reel", "when": WHEN, "media": ["media/w/r.mp4"]}, repo, now=NOW)

    class Boom(FakeClient):
        def fb_schedule(self, *a):
            raise RuntimeError("nope")
    O.run(st, Boom(), now=NOW, repo=repo)
    assert O.load(st)["a"]["errors"] == ["facebook: nope"]
    O.run(st, FakeClient(), now=NOW, repo=repo)
    p = O.load(st)["a"]
    assert p["fb_id"] == "FBR" and p["errors"] == []


def test_meta_client_carousel_calls(monkeypatch):
    class R:
        def __init__(self, d): self.d, self.status_code, self.content, self.text = d, 200, b"1", ""
        def json(self): return self.d

    class Http:
        def __init__(self): self.posts = []
        def post(self, url, **kw):
            self.posts.append((url, kw.get("data")))
            if url.endswith("/media_publish"):
                return R({"id": "PUB"})
            return R({"id": f"C{len(self.posts)}"})
        def get(self, url, **kw): return R({"status_code": "FINISHED"})

    h = Http()
    c = S.MetaClient("P", "TOK", "IG", http=h, sleep=lambda s: None)
    out = c.ig_carousel(["u1", "u2"], "cap", NOW, now=lambda: NOW)
    assert out == "PUB"
    parent = h.posts[2][1]
    assert parent["media_type"] == "CAROUSEL" and parent["children"] == "C1,C2"
