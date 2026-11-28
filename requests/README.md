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
- Show the upload log: `{"command": "status"}`
- Read-only check that Drive, YouTube and Meta keys work: `{"command": "check"}`

`upload` is refused while `cloud.json` has `"enabled": false`. If a request arrives while another
run is busy, the next `tick` picks it up. Results are redacted before they are written.
