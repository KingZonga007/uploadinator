import json
from datetime import datetime, timezone

from uploadinator import devo_posts as D

NOW = datetime(2026, 11, 27, 3, 0, tzinfo=timezone.utc)  # Thu Nov 26 8pm AZ


def dev(n, status="published"):
    return {"number": n, "status": status, "title": f"Title {n}", "speaker": "Jonathan Baird",
            "opening": "Psalm 23:1", "exhortation": ["Para one.", "Para two."]}


def fetcher(devs, eps):
    def f(url):
        if url.endswith("episodes.json"):
            return json.dumps([{"number": n} for n in eps])
        n = int(url.rsplit("/", 1)[1][:-5])
        return json.dumps(devs[n]) if n in devs else None
    return f


def test_post_text():
    t = D.post_text(dev(155))
    assert t == "Title 155 | Psalm 23:1 Devotional\n\nPara one.\n\nPara two.\n\nJonathan\nMorning Devotional #155"


def test_schedules_oldest_first_on_mon_fri(tmp_path):
    devs = {1: dev(1), 2: dev(2, "draft"), 4: dev(4), 5: dev(5), 6: dev(6), 7: dev(7), 8: dev(8), 9: dev(9), 10: dev(10), 11: dev(11)}
    posted = []
    st = D.run(tmp_path, lambda img, msg, when: posted.append((msg, when)) or f"p{len(posted)}",
               lambda *a, **k: "card.jpg", fetch=fetcher(devs, range(1, 12)), now=NOW, echo=lambda m: None)
    nums = [int(m.split("#")[-1]) for m, _ in posted]
    assert nums[:3] == [1, 4, 5]                       # 2 is a draft, 3 has no devotional
    assert all(w.weekday() in (0, 4) and w.hour == 11 for _, w in posted)
    assert posted[0][1].isoformat() == "2026-11-27T11:00:00-07:00"   # Friday
    assert len(posted) == 8                            # 28 days of Mon/Fri
    # rerun: nothing new
    posted.clear()
    D.run(tmp_path, lambda *a: posted.append(a) or "x", lambda *a, **k: "c", fetch=fetcher(devs, range(1, 12)),
          now=NOW, echo=lambda m: None)
    assert posted == []


def test_failure_leaves_slot_open(tmp_path):
    def boom(*a):
        raise RuntimeError("nope")
    st = D.run(tmp_path, boom, lambda *a, **k: "c", fetch=fetcher({1: dev(1)}, [1]), now=NOW, echo=lambda m: None)
    assert st["posts"] == {}


def test_card_styles_rotate(tmp_path):
    devs = {n: dev(n) for n in range(1, 10)}
    styles = []
    D.run(tmp_path, lambda *a: "p", lambda *a, style=None: styles.append(style) or "c",
          fetch=fetcher(devs, range(1, 10)), now=NOW, echo=lambda m: None)
    assert styles[:4] == ["stage", "brick", "spotlight", "stage"]


def test_reset_future(tmp_path):
    devs = {n: dev(n) for n in range(1, 4)}
    D.run(tmp_path, lambda *a: "p", lambda *a, **k: "c", fetch=fetcher(devs, range(1, 4)), now=NOW, echo=lambda m: None)
    deleted = []
    removed = D.reset_future(tmp_path, deleted.append, now=NOW, echo=lambda m: None)
    assert removed == [1, 2, 3] and deleted == ["p", "p", "p"]
    assert D.load_state(tmp_path)["posts"] == {}
