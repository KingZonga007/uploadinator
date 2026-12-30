# Uploadinator (West Coast Revival)

Operations overview for all WCR repos and jobs: https://github.com/KingZonga007/wcr-site/blob/main/docs/operations.md

Daily Shorts to YouTube, Facebook and Instagram, YouTube comment replies, and Morning Devotional
posts on Facebook. Runs on GitHub Actions; nothing needs Ryan's Mac.

## How it works

| What | Where |
|---|---|
| New Shorts | Google Drive folder **WCR Shorts** (ryanmbaird@gmail.com), shared with the service account `uploadinator@red-archive-516121-m0.iam.gserviceaccount.com`. Finished files move to **WCR Shorts/Posted**. |
| Every 10 minutes (`tick` workflow) | Schedule Facebook reels up to 28 days ahead; publish Instagram reels at their post time (Instagram has no scheduling); devotional posts hourly (Mon/Fri 11am AZ slots, 28 days ahead); YouTube comment replies every 2 hours; aired status of the 50 newest YouTube uploads hourly to `state/aired.json` (westcoastrevival.org reads it to add only aired episodes); move fully posted files to Posted. |
| Facebook/Instagram comments (every 2 hours, `meta_engage.py`) | Like positive Facebook comments as the Page, hide spam, flag questions/prayer requests/negatives, queue the rest. Queue and flags go to the private Drive file "WCR Meta comment queue.json" (`meta_queue_file` in `cloud.json`). The "WCR Meta comment replies" scheduled task (Claude) writes a reply for each person and commits a `meta-reply` request. Meta's rules require replies tailored to each person, so there is no fixed reply list for Meta. One reply per comment; replies are never answered. |
| On request (`command` workflow) | Claude commits `requests/<name>.json`; results land in `requests/results/`. See `requests/README.md`. |
| Progress | `state/` in this repo, committed by the workflows: `upload-log.json`, `comments-state.json`, `comment_matrix.json`, `devo-posts-state.json`, `hearts-done.json`, `timers.json`. |
| On/off switch | `"enabled"` in `cloud.json` (also holds the Drive folder ID). |
| Secrets | GitHub repo secrets: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`, `META_PAGE_ID`, `META_PAGE_TOKEN`, `META_IG_USER_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON`. Never commit them; logs redact tokens. |

Google Cloud project: **WCR Automation** (`red-archive-516121-m0`), Drive API enabled, service account `uploadinator`.

## Ryan's flow

1. Save each finished Short into **WCR Shorts** in Google Drive, named `<episode><E|W> <title>.mp4` (E = exhortation, W = worship), e.g. `135E God is good.mp4`.
2. Tell Claude "upload" (optionally with a start date). Claude commits `{"command": "upload", "start": "YYYY-MM-DD"}`. The workflow plans one Short per day, uploads to YouTube (scheduled, playlist "Worship is Warfare Shorts"), and reports titles and times.
3. Claude sets each Short's **Related video** in YouTube Studio (no API for it), then commits `{"command": "mark-related", "file": "..."}`.
4. Everything else is automatic: Facebook is scheduled within 28 days of the post, Instagram posts at its time, the file moves to Posted when all steps are done.

Post times (Arizona) are in `uploadinator/shorts.py` (`POST_TIMES`). Titles, descriptions and hashtags are built there too.

## Comment hearts

YouTube's API can't like or heart comments. The "WCR YouTube comment likes + hearts" scheduled task (Claude, in Chrome) reads `state/comments-state.json` (`to_heart`), hearts them in Studio, and records ids in `state/hearts-done.json`, pushing to this repo.

## Development

```bash
pip install -e ".[dev]"
pytest
python -m uploadinator cloud status      # needs no secrets
```

Bugs are fixed red/green TDD (see `CLAUDE.md`).
