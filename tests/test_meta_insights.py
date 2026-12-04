from datetime import date

from uploadinator import meta_insights as MI


class G:
    def __init__(self):
        self.calls = []

    def get(self, path, **p):
        self.calls.append((path, p))
        if path.endswith("/insights"):
            if p.get("metric") == "page_video_views":
                raise RuntimeError("Meta API: invalid metric")
            return {"data": [{"name": p["metric"], "values": [{"value": 2}, {"value": 3}]}]}
        if path.endswith("/video_insights"):
            return {"data": [{"name": "blue_reels_play_count", "values": [{"value": 40}]}]}
        return {"name": "West Coast Revival"}

    def pages(self, path, **p):
        if path.endswith("/posts"):
            return [{"id": "p1", "message": "hi", "reactions": {"summary": {"total_count": 4}}}]
        if path.endswith("/video_reels"):
            return [{"id": "r1"}]
        if path.endswith("/media"):
            return [{"id": "m1", "like_count": 9}]
        if path.endswith("/tags"):
            return [{"username": "fan", "permalink": "u"}]
        return []


def test_report_sums_metrics_and_survives_retired_ones():
    r = MI.report(G(), "page", "ig", today=date(2026, 12, 7))
    assert r["facebook"]["last_7"]["page_follows"] == 3  # latest total
    assert r["facebook"]["last_7"]["page_post_engagements"] == 5  # daily values summed
    assert "page_video_views" not in r["facebook"]["last_7"]
    assert any("page_video_views" in e for e in r["errors"])
    assert r["facebook"]["posts"][0]["reactions"] == 4
    assert r["facebook"]["reels"][0]["blue_reels_play_count"] == 40
    assert r["instagram"]["media"][0]["likes"] == 9 and r["instagram"]["tagged"][0]["username"] == "fan"


def test_follower_total_is_latest_value_not_a_sum():
    data = [{"name": "page_follows", "values": [{"value": 2790}, {"value": 2795}, {"value": 2801}]},
            {"name": "page_daily_follows_unique", "values": [{"value": 5}, {"value": 6}]}]
    out = MI._sum_values(data)
    assert out["page_follows"] == 2801 and out["page_daily_follows_unique"] == 11
