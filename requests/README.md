# Requests

Claude adds a JSON file here and pushes; the `command` workflow runs it and writes the result to
`results/<same name>.json`, then removes the request. Name files `YYYYMMDD-HHMM-<command>.json`.

- Upload new Shorts from the Drive folder, one per day from START (Arizona):
  `{"command": "upload", "start": "2026-12-06"}`
- Record that the Related video was set in YouTube Studio:
  `{"command": "mark-related", "file": "135E God is good.mp4"}`
- Show the upload log: `{"command": "status"}`
- Read-only check that Drive, YouTube and Meta keys work: `{"command": "check"}`
