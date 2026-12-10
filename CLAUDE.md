# Uploadinator

Operations overview for all WCR repos and jobs: https://github.com/KingZonga007/wcr-site/blob/main/docs/operations.md

CLI tool for uploading short-form videos (Reels/Shorts) to multiple social media platforms.

## Bug Resolution Policy

**All bugs must be resolved using red/green TDD — no exceptions:**

1. **Red**: Write a failing test that reproduces the bug. Run it and confirm it fails before touching implementation code.
2. **Green**: Write the minimum implementation code to make that test pass.
3. **Refactor**: Clean up without breaking the test.

Never fix a bug without a test that would have caught it.

## Project Structure

```
uploadinator/
  models.py          — VideoMetadata, UploadResult dataclasses
  config.py          — .env-based credential loading
  cli.py             — Click CLI entrypoint
  shorts.py          — Shorts pipeline (plan, YouTube, Meta, finish)
  shorts_cli.py      — `shorts` (Mac) and `cloud` (GitHub Actions) commands
  cloud.py           — Drive source, tick, upload, timers
  comments.py        — YouTube comment replies
  devo_posts.py / devo_card.py — Facebook devotional posts and cards
  uploaders/
    base.py          — abstract BaseUploader
    youtube.py       — YouTube Data API v3
    twitter.py       — Twitter/X API v2 + v1.1 media upload
    instagram.py     — Meta Graph API (Reels)
    tiktok.py        — TikTok Content Posting API v2
    facebook.py      — Meta Graph API (Facebook Reels)
tests/               — pytest suite mirroring package structure
docs/                — per-platform credential setup guides
```

## Cloud runner (how this repo is used now)

See `README.md`. Production runs on GitHub Actions (`.github/workflows/tick.yml`, `command.yml`),
with state in `state/` and Shorts in the "WCR Shorts" Google Drive folder. `cloud.json` is the
on/off switch. Claude triggers uploads and Related-video marks by committing `requests/*.json`.
Never commit secrets or Shorts video files (public one-off post media under `media/` is the exception). Run `pytest` before pushing.

## Development

```bash
pip install -e ".[dev]"
pytest
pytest -v tests/uploaders/test_youtube.py   # single uploader
```

## Credentials

Copy `.env.example` to `.env` and fill in your credentials. See `docs/` for per-platform
OAuth setup guides. `.env` is gitignored and must never be committed.

## CLI Usage

```bash
# Upload to all configured platforms
uploadinator upload video.mp4 --title "My Reel" --description "Check this out" --tags travel food

# Upload to specific platforms
uploadinator upload video.mp4 --title "My Reel" --platforms youtube instagram

# JSON output (useful for scripting / Claude tool use)
uploadinator upload video.mp4 --title "My Reel" --output json

# Use a specific .env file
uploadinator upload video.mp4 --title "My Reel" --env /path/to/.env
```

## Exit Codes

- `0` — all uploads succeeded
- `1` — one or more uploads failed (details in stderr or JSON output)
