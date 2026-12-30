# Requests

Claude adds a JSON file here and pushes; the `command` workflow runs it and writes the result to
`results/<same name>.json`, then removes the request. Name files `YYYYMMDD-HHMM-<command>.json`.

- Upload new Shorts from the Drive folder, one per day from START (Arizona):
  `{"command": "upload", "start": "2026-12-06"}`
- Record that the Related video was set in YouTube Studio:
  `{"command": "mark-related", "file": "135E God is good.mp4"}`
- Mark Facebook/Instagram done by hand (a missed post Ryan handled himself), so the file can move
  to Posted: `{"command": "mark-meta", "file": "135E God is good.mp4"}`
- Run one tick now (same as the 10-minute schedule): `{"command": "tick"}`
- English captions of a WCR video, as text plus timed lines (for devotional drafts):
  `{"command": "transcript", "video": "ylAVsIq0ZT4"}`
- Weekly review data, read-only (GA4 last 7 days vs previous 7, Search Console last 28 days):
  `{"command": "analytics", "drive_file": "1qRNIlNYzK7AxoW8xP6DhVZgyB7tcZGca"}`. The data goes only to
  that Drive file ("WCR analytics (latest).json" in WCR Reports); the result here just says it ran.
- Facebook/Instagram comments now (same as the 2-hour tick step): `{"command": "meta-collect"}`. Likes
  positive Facebook comments, hides spam, and writes the reply queue and flagged list to the private
  Drive file in `cloud.json` (`meta_queue_file`, "WCR Meta comment queue.json"), never to this repo.
- Post Claude-written replies from that queue (each written for that person; identical texts are
  refused): `{"command": "meta-reply", "replies": [{"platform": "facebook", "id": "<comment id>",
  "message": "...", "author_key": "<from queue>", "private": "optional one DM"}], "done": ["<ids
  handled without a reply>"]}`. Add `"force": true` to a reply to answer a flagged comment.
  One reply per comment and never a reply to a reply: each comment is checked on Meta just before
  posting and skipped if it is a reply or WCR already answered it, even with `force`.
- Read-only test of the one-reply check (posts nothing): `{"command": "meta-check", "comments":
  [{"platform": "facebook", "id": "<comment id>"}]}`
- Hide comments (reversible in Business Suite):
  `{"command": "meta-hide", "comments": [{"platform": "facebook", "id": "<comment id>"}]}`
- Weekly Facebook/Instagram numbers and posts that tag WCR, read-only:
  `{"command": "meta-insights", "drive_file": "1lAukEtyXrcf5hymw7K0ynKMSycSuZYwk"}`
- Meta Page token scopes and expiry: `{"command": "meta-token"}`
- One-off Facebook + Instagram post (not a Short) at a set time. Commit the media under
  `media/<slug>/` first (carousel images must be .jpg; Instagram fetches them from raw GitHub URLs):
  `{"command": "post", "id": "wrap-2026-reel", "kind": "reel", "when": "2026-12-10T11:30:00-07:00",
  "media": ["media/2026-wrapped/reel.mp4"], "title": "...", "caption": "..."}` or `"kind": "carousel"`
  with 2 to 10 images. Queued in `state/oneoff-posts.json`; each tick schedules Facebook and publishes
  Instagram when due.
- Show the upload log: `{"command": "status"}`
- Read-only check that Drive, YouTube and Meta keys work: `{"command": "check"}`

`upload` is refused while `cloud.json` has `"enabled": false`. If a request arrives while another
run is busy, the next `tick` picks it up. Results are redacted before they are written.
