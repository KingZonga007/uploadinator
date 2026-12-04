"""Weekly Facebook and Instagram numbers for the Monday growth review (read-only).

The "meta-insights" request writes this to a private Drive file; nothing goes in this public repo.
Meta retired impressions and reach in 2025-2026; this uses views and unique viewers instead.
Each metric is read on its own so one retired or missing metric never stops the report.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

PAGE_METRICS = ["page_follows", "page_daily_follows_unique", "page_total_media_view_unique",
                "page_media_view", "page_post_engagements", "page_video_views"]
POST_METRICS = ["post_total_media_view_unique", "post_media_view"]
REEL_METRICS = ["blue_reels_play_count", "post_video_avg_time_watched", "post_video_followers",
                "post_video_social_actions"]
IG_ACCOUNT_METRICS = ["views", "reach", "accounts_engaged", "total_interactions", "follows_and_unfollows",
                      "profile_links_taps"]
IG_MEDIA_METRICS = ["views", "reach", "saved", "shares", "total_interactions"]


def _safe(errors: list, label: str, fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        errors.append(f"{label}: {str(e)[:200]}")
        return None


LEVEL_METRICS = {"page_follows", "page_fans", "followers_count"}  # running totals: latest value


def _sum_values(data: list[dict]) -> dict:
    out = {}
    for m in data:
        vals = m.get("values", [])
        if vals and m["name"] in LEVEL_METRICS:
            out[m["name"]] = vals[-1].get("value")
        elif vals and isinstance(vals[0].get("value"), (int, float)):
            out[m["name"]] = sum(v.get("value", 0) for v in vals)
        elif m.get("total_value") is not None:
            out[m["name"]] = m["total_value"].get("value")
        else:
            out[m["name"]] = vals[-1].get("value") if vals else None
    return out


def _metric_block(g, obj: str, metrics: list[str], errors: list, label: str, **params) -> dict:
    out = {}
    for m in metrics:
        r = _safe(errors, f"{label} {m}", lambda m=m: g.get(f"{obj}/insights", metric=m, **params))
        if r:
            out.update(_sum_values(r.get("data", [])))
    return out


def report(g, page_id: str, ig_id: Optional[str], today: Optional[date] = None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    end = today
    w1 = (end - timedelta(days=7), end)
    w0 = (end - timedelta(days=14), end - timedelta(days=7))

    def ts(d):
        return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())

    errors: list[str] = []
    fb = {"page": _safe(errors, "page", lambda: g.get(page_id, fields="name,followers_count,fan_count")),
          "last_7": _metric_block(g, page_id, PAGE_METRICS, errors, "page", period="day",
                                  since=ts(w1[0]), until=ts(w1[1])),
          "prev_7": _metric_block(g, page_id, PAGE_METRICS, errors, "page", period="day",
                                  since=ts(w0[0]), until=ts(w0[1])),
          "posts": [], "reels": []}
    posts = _safe(errors, "posts", lambda: g.pages(
        f"{page_id}/posts", limit_pages=1, limit=25, since=ts(end - timedelta(days=28)),
        fields="id,created_time,message,permalink_url,shares,"
               "reactions.summary(true).limit(0),comments.summary(true).limit(0)")) or []
    for p in posts:
        fb["posts"].append({
            "id": p["id"], "created": p.get("created_time"), "text": (p.get("message") or "")[:100],
            "url": p.get("permalink_url"), "shares": (p.get("shares") or {}).get("count", 0),
            "reactions": (p.get("reactions") or {}).get("summary", {}).get("total_count"),
            "comments": (p.get("comments") or {}).get("summary", {}).get("total_count"),
            **_metric_block(g, p["id"], POST_METRICS, errors, "post", period="lifetime")})
    reels = _safe(errors, "reels", lambda: g.pages(
        f"{page_id}/video_reels", limit_pages=1, limit=25, fields="id,description,created_time,permalink_url")) or []
    for r in reels[:25]:
        vi = _safe(errors, f"reel {r['id']}", lambda r=r: g.get(f"{r['id']}/video_insights",
                                                                  metric=",".join(REEL_METRICS)))
        fb["reels"].append({"id": r["id"], "created": r.get("created_time"),
                            "text": (r.get("description") or "")[:100], "url": r.get("permalink_url"),
                            **(_sum_values(vi.get("data", [])) if vi else {})})

    ig = None
    if ig_id:
        ig = {"account": _safe(errors, "ig account",
                               lambda: g.get(ig_id, fields="username,followers_count,media_count")),
              "last_7": _metric_block(g, ig_id, IG_ACCOUNT_METRICS, errors, "ig", period="day",
                                      metric_type="total_value", since=ts(w1[0]), until=ts(w1[1])),
              "prev_7": _metric_block(g, ig_id, IG_ACCOUNT_METRICS, errors, "ig", period="day",
                                      metric_type="total_value", since=ts(w0[0]), until=ts(w0[1])),
              "media": [], "tagged": []}
        media = _safe(errors, "ig media", lambda: g.pages(
            f"{ig_id}/media", limit_pages=1, limit=25,
            fields="id,caption,media_product_type,timestamp,permalink,like_count,comments_count")) or []
        for m in media:
            ig["media"].append({
                "id": m["id"], "created": m.get("timestamp"), "type": m.get("media_product_type"),
                "text": (m.get("caption") or "")[:100], "url": m.get("permalink"),
                "likes": m.get("like_count"), "comments": m.get("comments_count"),
                **_metric_block(g, m["id"], IG_MEDIA_METRICS, errors, "ig media")})
        tags = _safe(errors, "ig tags", lambda: g.pages(
            f"{ig_id}/tags", limit_pages=1, limit=25, fields="id,username,caption,permalink,timestamp")) or []
        ig["tagged"] = [{"username": t.get("username"), "created": t.get("timestamp"),
                         "url": t.get("permalink"), "text": (t.get("caption") or "")[:150]} for t in tags]
    return {"generated": datetime.now(timezone.utc).isoformat(),
            "windows": {"last_7": [str(w1[0]), str(w1[1])], "prev_7": [str(w0[0]), str(w0[1])]},
            "facebook": fb, "instagram": ig, "errors": errors}
