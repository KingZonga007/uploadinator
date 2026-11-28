#!/usr/bin/env bash
# Commit state/ changes made by a workflow run. Retries on a race with another push.
set -u
git config user.name "uploadinator-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add state requests
if git diff --cached --quiet; then
  echo "state unchanged"
  exit 0
fi
git commit -q -m "state: $1"
for i in 1 2 3 4 5; do
  if git pull -q --rebase origin "${GITHUB_REF_NAME:-main}" && git push -q origin "HEAD:${GITHUB_REF_NAME:-main}"; then
    echo "state saved"
    exit 0
  fi
  sleep $((i * 3))
done
echo "could not save state" >&2
exit 1
