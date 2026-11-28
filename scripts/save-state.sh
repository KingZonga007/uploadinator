#!/usr/bin/env bash
# Commit state/ changes made by a workflow run, then push. Runs are serialized (concurrency group
# "state") and start from the newest main, so this run's state is the newest. If a push races
# another writer (the hearts task, or Claude adding a request), rebase and keep this run's version
# of any line both touched.
set -euo pipefail
git config user.name "uploadinator-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
mkdir -p requests
git add state requests
if git diff --cached --quiet; then
  echo "state unchanged"
  exit 0
fi
git commit -q -m "state: $1"
branch="${GITHUB_REF_NAME:-main}"
for i in 1 2 3 4 5; do
  if git pull -q --rebase -X theirs origin "$branch" && git push -q origin "HEAD:$branch"; then
    echo "state saved"
    exit 0
  fi
  git rebase --abort 2>/dev/null || true
  sleep $((i * 3))
done
echo "could not save state" >&2
exit 1
