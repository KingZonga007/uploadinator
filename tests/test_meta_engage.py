from datetime import datetime, timedelta, timezone

import pytest

from uploadinator import meta_engage as E

NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
PAGE, IG = "page1", "ig1"


def ts(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S+0000")


class FakeGraph:
    """Records posts; serves canned GET data by path prefix."""

    def __init__(self, fb=None, ig=None, fail=()):
        self.fb, self.ig = fb or [], ig or []
        self.posts, self.json_posts, self.fail = [], [], set(fail)
        self.meta = type("M", (), {"token": "t"})()

    def pages(self, path, limit_pages=3, **params):
        if path == f"{PAGE}/posts":
            return [{"id": "post1", "message": "Morning Devotional #150"}]
        if path == f"{PAGE}/video_reels":
            return []
        if path == "post1/comments":
            return self.fb
        if path == f"{IG}/media":
            return [{"id": "m1", "caption": "Behold Our God", "timestamp": ts(NOW - timedelta(days=1))}]
        if path == "m1/comments":
            return self.ig
        return []

    def get(self, path, **params):
        return {}

    def post(self, path, **data):
        if path in self.fail:
            raise RuntimeError("Meta API: boom")
        self.posts.append((path, data))
        return {"success": True}

    def post_json(self, path, body):
        self.json_posts.append((path, body))
        return {"id": "m"}


def fbc(cid, text, hours_ago=1, who=("u1", "Linda Smith"), replied=False, liked=False):
    return {"id": cid, "message": text, "created_time": ts(NOW - timedelta(hours=hours_ago)),
            "from": {"id": who[0], "name": who[1]}, "can_reply_privately": True, "user_likes": liked,
            "comments": {"data": [{"from": {"id": PAGE}}]} if replied else {"data": []}}


def igc(cid, text, user="fan1", hours_ago=1):
    return {"id": cid, "text": text, "timestamp": ts(NOW - timedelta(hours=hours_ago)), "username": user,
            "from": {"id": "igu-" + user, "username": user}, "replies": {"data": []}}


def seeded(tmp_path, since=NOW - timedelta(days=3)):
    st = E.load_state(tmp_path)
    st["since"] = since.isoformat()
    E.save_state(tmp_path, st)


def run(tmp_path, g, previous=None):
    out = {}
    r = E.collect(tmp_path, g, PAGE, IG, now=NOW, write_private=out.update, echo=lambda m: None,
                  ig_username="westcoastrevival", previous=previous)
    return r, out


def test_first_run_only_sets_start(tmp_path):
    g = FakeGraph(fb=[fbc("c1", "Amen")])
    r = E.collect(tmp_path, g, PAGE, IG, now=NOW, echo=lambda m: None)
    assert r == {"first_run": True} and g.posts == []


def test_positive_fb_comment_is_liked_and_queued(tmp_path):
    seeded(tmp_path)
    g = FakeGraph(fb=[fbc("c1", "Amen, this blessed me today")])
    r, out = run(tmp_path, g)
    assert ("c1/likes", {}) in g.posts
    assert r["liked"] == 1 and r["queued"] == 1
    q = out["queue"][0]
    assert q["first_name"] == "Linda" and q["first_time"] and q["private_ok"]
    # second run: still queued (no reply yet) but not liked again
    g2 = FakeGraph(fb=[fbc("c1", "Amen, this blessed me today")])
    r2, out2 = run(tmp_path, g2)
    assert g2.posts == [] and r2["queued"] == 1


def test_spam_hidden_and_listed_privately(tmp_path):
    seeded(tmp_path)
    g = FakeGraph(fb=[fbc("c1", "Invest with me, DM me on whatsapp")], ig=[igc("i1", "crypto gains http://x.co")])
    r, out = run(tmp_path, g)
    assert ("c1", {"is_hidden": "true"}) in g.posts and ("i1", {"hide": "true"}) in g.posts
    assert r["hidden"] == 2 and len(out["hidden"]) == 2 and out["queue"] == []


def test_wcr_links_are_not_spam():
    assert E.spam_reason("found you at westcoastrevival.org!") is None


def test_questions_and_prayer_requests_are_flagged_not_answered(tmp_path):
    seeded(tmp_path)
    g = FakeGraph(fb=[fbc("c1", "What key is this in?"), fbc("c2", "Please pray for my mom", who=("u2", "Bo"))])
    r, out = run(tmp_path, g)
    assert r["flagged"] == 2 and g.posts == [] and {f["id"] for f in out["flagged"]} == {"c1", "c2"}


def test_flagged_items_kept_for_a_week(tmp_path):
    seeded(tmp_path)
    old = {"id": "old", "created": ts(NOW - timedelta(days=2)), "text": "?", "platform": "facebook"}
    stale = {"id": "stale", "created": ts(NOW - timedelta(days=9)), "text": "?", "platform": "facebook"}
    _, out = run(tmp_path, FakeGraph(), previous={"flagged": [old, stale]})
    assert [f["id"] for f in out["flagged"]] == ["old"]


def test_skips_own_already_replied_and_old(tmp_path):
    seeded(tmp_path)
    g = FakeGraph(fb=[fbc("c1", "Amen", who=(PAGE, "WCR")), fbc("c2", "Amen", replied=True),
                      fbc("c3", "Amen", hours_ago=24 * 5)],
                  ig=[igc("i1", "Love this", user="westcoastrevival")])
    r, out = run(tmp_path, g)
    assert out["queue"] == []                      # c3 is before `since`
    assert r["liked"] == 0


def test_comment_past_reply_window_is_liked_but_not_queued(tmp_path):
    seeded(tmp_path, since=NOW - timedelta(days=20))
    g = FakeGraph(fb=[fbc("c1", "Beautiful", hours_ago=24 * 8)])
    r, out = run(tmp_path, g)
    assert r["liked"] == 1 and out["queue"] == []


def test_instagram_positive_is_queued_without_like(tmp_path):
    seeded(tmp_path)
    g = FakeGraph(ig=[igc("i1", "This song is everything")])
    r, out = run(tmp_path, g)
    assert g.posts == [] and out["queue"][0]["platform"] == "instagram"


def test_reply_posts_and_marks_handled(tmp_path):
    seeded(tmp_path)
    g = FakeGraph()
    replies = [{"platform": "facebook", "id": "c1", "message": "Amen, Linda. Psalm 46 carried us too.",
                "author_key": "k1"},
               {"platform": "instagram", "id": "i1", "message": "So glad Behold Our God met you today!",
                "private": "Here is the free chart: https://westcoastrevival.org/songs/behold-our-god/"}]
    r = E.reply(tmp_path, g, PAGE, replies, now=NOW, echo=lambda m: None)
    assert r["replied"] == 2
    assert ("c1/comments", {"message": replies[0]["message"]}) in g.posts
    assert ("i1/replies", {"message": replies[1]["message"]}) in g.posts
    assert g.json_posts[0][1]["recipient"] == {"comment_id": "i1"}
    st = E.load_state(tmp_path)
    assert {"c1", "i1"} <= set(st["handled"]) and "k1" in st["linked"]
    # a second identical request does nothing
    r2 = E.reply(tmp_path, FakeGraph(), PAGE, replies, now=NOW, echo=lambda m: None)
    assert r2["replied"] == 0 and len(r2["skipped"]) == 2


def test_reply_failure_is_reported_and_not_marked(tmp_path):
    seeded(tmp_path)
    g = FakeGraph(fail={"c1/comments"})
    r = E.reply(tmp_path, g, PAGE, [{"platform": "facebook", "id": "c1", "message": "Amen, Linda!"}],
                now=NOW, echo=lambda m: None)
    assert r["replied"] == 0 and r["errors"] and "c1" not in E.load_state(tmp_path)["handled"]


@pytest.mark.parametrize("bad", [
    [{"platform": "facebook", "id": "a", "message": "Amen!"}, {"platform": "facebook", "id": "b", "message": "amen! "}],
    [{"platform": "facebook", "id": "a", "message": "Yes — amen"}],
    [{"platform": "tiktok", "id": "a", "message": "Hi"}],
    [{"platform": "facebook", "id": "a"}],
    [{"platform": "facebook", "id": str(i), "message": f"Thanks {i}"} for i in range(41)],
])
def test_validate_refuses_template_like_or_bad_batches(bad):
    with pytest.raises(ValueError):
        E.validate(bad)


def test_author_key_is_hashed():
    k = E.author_key("facebook", "12345")
    assert "12345" not in k and len(k) == 16


class ReelTwiceGraph(FakeGraph):
    def pages(self, path, limit_pages=3, **params):
        if path == f"{PAGE}/video_reels":
            return [{"id": "reel1", "updated_time": ts(NOW)}]
        if path == "reel1/comments":
            return self.fb
        return super().pages(path, limit_pages, **params)


def test_comment_seen_on_post_and_reel_is_queued_once(tmp_path):
    seeded(tmp_path)
    g = ReelTwiceGraph(fb=[fbc("c1", "Amen")])
    r, out = run(tmp_path, g)
    assert r["queued"] == 1 and len(out["queue"]) == 1 and r["liked"] == 1


UNREADABLE = ("Meta API: {'message': \"(#100) Object does not exist, cannot be loaded due to missing "
              "permission or reviewable feature, or does not support this operation.\", "
              "'type': 'OAuthException', 'code': 100}")


class ScheduledReelGraph(FakeGraph):
    """A Reel the Shorts pipeline scheduled ahead is listed but its comments can't be read yet."""

    def __init__(self, err=UNREADABLE, **kw):
        super().__init__(**kw)
        self.err = err

    def pages(self, path, limit_pages=3, **params):
        if path == f"{PAGE}/video_reels":
            return [{"id": "sched1", "updated_time": ts(NOW)}]
        if path == "sched1/comments":
            raise RuntimeError(self.err)
        return super().pages(path, limit_pages, **params)


def test_unreadable_scheduled_reel_does_not_block_other_comments(tmp_path):
    seeded(tmp_path)
    r, out = run(tmp_path, ScheduledReelGraph(fb=[fbc("c1", "Amen, this blessed me today")]))
    assert r["errors"] == [] and r["queued"] == 1 and len(out["queue"]) == 1


def test_other_read_errors_still_reported(tmp_path):
    seeded(tmp_path)
    r, _ = run(tmp_path, ScheduledReelGraph(err="Meta API: {'code': 4, 'message': 'rate limit'}",
                                            fb=[fbc("c1", "Amen")]))
    assert any("facebook read" in e for e in r["errors"])


def test_unknown_authors_do_not_share_a_key(tmp_path):
    seeded(tmp_path)
    a, b = fbc("c1", "Amen"), fbc("c2", "Beautiful")
    a.pop("from"), b.pop("from")
    _, out = run(tmp_path, FakeGraph(fb=[a, b]))
    assert out["queue"][0]["author_key"] is None and out["queue"][0]["first_time"] is None


def test_hide_on_request(tmp_path):
    seeded(tmp_path)
    g = FakeGraph()
    r = E.hide(tmp_path, g, [{"platform": "facebook", "id": "c1"}, {"platform": "instagram", "id": "i1"}])
    assert r["hidden"] == 2 and ("c1", {"is_hidden": "true"}) in g.posts and ("i1", {"hide": "true"}) in g.posts
    assert {"c1", "i1"} <= set(E.load_state(tmp_path)["hidden"])


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.content = data, status, b"x"

    def json(self):
        return self._d


class Http:
    def __init__(self, data, status=200):
        self.data, self.status, self.calls = data, status, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return Resp(self.data, self.status)


def test_page_token_from_user_token():
    http = Http({"access_token": "PAGE", "id": "p"})
    assert E.resolve_page_token("p", "USER", http=http) == "PAGE"


def test_page_token_kept_when_already_a_page_token():
    assert E.resolve_page_token("p", "PAGE", http=Http({"error": {"message": "x"}}, 400)) == "PAGE"
    assert E.resolve_page_token("p", "PAGE", http=Http({"id": "p"})) == "PAGE"


class ThreadGraph(FakeGraph):
    """Serves the live view of a comment, read just before replying."""

    def __init__(self, nodes, **kw):
        super().__init__(**kw)
        self.nodes = nodes

    def get(self, path, **params):
        node = self.nodes[path]
        if isinstance(node, Exception):
            raise node
        return node


def one(cid, platform="facebook", **extra):
    return {"platform": platform, "id": cid, "message": f"Thank you, {cid}!", **extra}


def test_never_replies_to_a_reply_even_when_forced(tmp_path):
    seeded(tmp_path)
    g = ThreadGraph({"r1": {"parent": {"id": "c1"}}, "r2": {"parent_id": "i1"}})
    r = E.reply(tmp_path, g, PAGE, [one("r1", force=True, private="Chart link"), one("r2", "instagram")],
                now=NOW, echo=lambda m: None, ig_id=IG)
    assert g.posts == [] and g.json_posts == []
    assert r["replied"] == 0 and r["skipped"] == ["r1", "r2"] and r["errors"] == []
    assert {"r1", "r2"} <= set(E.load_state(tmp_path)["handled"])


def test_only_one_reply_when_wcr_already_answered_even_when_forced(tmp_path):
    seeded(tmp_path)
    g = ThreadGraph({
        "c1": {"comments": {"data": [{"from": {"id": "u9"}}, {"from": {"id": PAGE}}]}},
        "i1": {"replies": {"data": [{"username": "westcoastrevival", "from": {"id": "other-id"}}]}},
        IG: {"username": "westcoastrevival"},
    })
    r = E.reply(tmp_path, g, PAGE, [one("c1", force=True), one("i1", "instagram", force=True)],
                now=NOW, echo=lambda m: None, ig_id=IG)
    assert g.posts == [] and r["skipped"] == ["c1", "i1"]


def test_others_answering_a_comment_does_not_block_our_one_reply(tmp_path):
    seeded(tmp_path)
    g = ThreadGraph({"c1": {"comments": {"data": [{"from": {"id": "u9"}}]}}})
    r = E.reply(tmp_path, g, PAGE, [one("c1")], now=NOW, echo=lambda m: None)
    assert r["replied"] == 1


def test_same_comment_twice_in_one_batch_is_answered_once(tmp_path):
    seeded(tmp_path)
    g = FakeGraph()
    twice = [one("c1", force=True), {**one("c1", force=True), "message": "And again"}]
    r = E.reply(tmp_path, g, PAGE, twice, now=NOW, echo=lambda m: None)
    assert r["replied"] == 1 and len(g.posts) == 1 and r["skipped"] == ["c1"]


def test_no_reply_when_the_thread_cannot_be_checked(tmp_path):
    seeded(tmp_path)
    g = ThreadGraph({"c1": RuntimeError("Meta API: rate limit")})
    r = E.reply(tmp_path, g, PAGE, [one("c1")], now=NOW, echo=lambda m: None)
    assert g.posts == [] and r["errors"] and "c1" not in E.load_state(tmp_path)["handled"]


def test_check_reads_the_live_thread_and_posts_nothing(tmp_path):
    g = ThreadGraph({"c1": {"comments": {"data": [{"from": {"id": PAGE}}]}}, "r1": {"parent": {"id": "c1"}},
                     "c2": {}, "bad": RuntimeError("Meta API: nope")})
    r = E.check(g, PAGE, IG, [{"platform": "facebook", "id": i} for i in ("c1", "r1", "c2", "bad")])
    assert g.posts == [] and g.json_posts == []
    assert r["checked"] == [{"id": "c1", "would_skip": "already answered"}, {"id": "r1", "would_skip": "it is a reply"},
                            {"id": "c2", "would_skip": None}]
    assert r["errors"] == ["bad: Meta API: nope"]
