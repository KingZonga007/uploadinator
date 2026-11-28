from datetime import datetime, timezone
from unittest.mock import MagicMock

from uploadinator import comments as C

MATRIX = {"rules": [{"name": "praise", "match": ["amen", "beautiful"], "replies": ["Amen, thank you!"]}],
          "default": ["Thanks for watching!"]}
T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
ME = "UCwcr"


def thread(cid, text, when="2026-12-01T13:00:00Z", author="UCfan", replies=()):
    return {"snippet": {"topLevelComment": {"id": cid, "snippet": {
        "textDisplay": text, "publishedAt": when, "videoId": "v1",
        "authorDisplayName": "Fan", "authorChannelId": {"value": author}}}},
        "replies": {"comments": [{"snippet": {"authorChannelId": {"value": a}}} for a in replies]}}


def svc(threads):
    s = MagicMock()
    s.channels.return_value.list.return_value.execute.return_value = {"items": [{"id": ME}]}
    s.commentThreads.return_value.list.return_value.execute.return_value = {"items": threads}
    return s


def test_pick_and_flag():
    assert C.pick_reply("Amen! so good", MATRIX) == "Amen, thank you!"
    assert C.pick_reply("love this", MATRIX) == "Thanks for watching!"
    assert C.should_flag("What key is this in?")
    assert C.should_flag("check my channel www.spam.com")
    assert C.should_flag("please pray for my mom")
    assert C.should_flag("Amen!") is None


def test_first_run_only_sets_start(tmp_path):
    s = svc([thread("c1", "Amen")])
    st = C.run(tmp_path, s, MATRIX, now=T0, echo=lambda m: None)
    assert st["since"] == T0.isoformat()
    s.comments.return_value.insert.assert_not_called()


def test_replies_flags_and_skips(tmp_path):
    C.run(tmp_path, svc([]), MATRIX, now=T0, echo=lambda m: None)
    threads = [
        thread("old", "Amen", when="2026-11-30T00:00:00Z"),
        thread("mine", "Amen", author=ME),
        thread("done", "Amen", replies=[ME]),
        thread("q", "What chords?"),
        thread("ok", "Beautiful worship"),
    ]
    s = svc(threads)
    st = C.run(tmp_path, s, MATRIX, now=T0, echo=lambda m: None)
    calls = s.comments.return_value.insert.call_args_list
    assert len(calls) == 1
    assert calls[0].kwargs["body"]["snippet"] == {"parentId": "ok", "textOriginal": "Amen, thank you!"}
    assert [f["id"] for f in st["flagged"]] == ["q"]
    assert [h["id"] for h in st["to_heart"]] == ["ok"]
    # second run: nothing new
    s2 = svc(threads)
    C.run(tmp_path, s2, MATRIX, now=T0, echo=lambda m: None)
    s2.comments.return_value.insert.assert_not_called()


def test_no_matrix_does_nothing(tmp_path):
    C.run(tmp_path, svc([]), MATRIX, now=T0, echo=lambda m: None)
    s = svc([thread("ok", "Beautiful")])
    st = C.run(tmp_path, s, None, now=T0, echo=lambda m: None)
    s.comments.return_value.insert.assert_not_called()
    assert st["handled"] == []


def test_wcr_matrix():
    import json, random
    m = json.load(open("state/comment_matrix.json"))
    r = random.Random(1)
    sfx = m["suffix"]
    assert sfx.endswith("https://linktr.ee/westcoastrevival")
    assert C.pick_reply("So true!", m, r) in ("Yes!" + sfx, "Amen!" + sfx)
    assert C.pick_reply("Hallelujah", m, r) in ("Praise God!" + sfx, "Amen!" + sfx)
    assert C.pick_reply("Thank you for this", m, r) in ("Thank you!" + sfx, "Thanks!" + sfx)
    assert C.pick_reply("🔥🔥🔥", m, r) in tuple(x + sfx for x in ("Amen!", "Thank you!", "Praise God!"))
    assert C.should_flag("this is boring")
    assert C.should_flag("worst song ever")
    assert C.should_flag("Praise God, so good") is None


def test_flag_whole_words_only():
    assert C.should_flag("There is now no condemnation") is None
    assert C.should_flag("This song helped me pass the day in His presence") is None
    assert C.should_flag("I read the book of Psalms") is None
    assert C.should_flag("He studied the word") is None
    assert C.should_flag("you are an idiot")


def test_link_once_per_person(tmp_path):
    m = dict(MATRIX, suffix=" LINK")
    C.run(tmp_path, svc([]), m, now=T0, echo=lambda x: None)
    s = svc([thread("a", "Amen"), thread("b", "Beautiful", when="2026-12-01T14:00:00Z")])
    C.run(tmp_path, s, m, now=T0, echo=lambda x: None)
    texts = [c.kwargs["body"]["snippet"]["textOriginal"] for c in s.comments.return_value.insert.call_args_list]
    assert texts[0].endswith(" LINK") and not texts[1].endswith(" LINK")
