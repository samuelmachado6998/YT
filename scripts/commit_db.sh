#!/usr/bin/env bash
# Saves the video register to the repository. Retries when someone else pushed in the meantime.
set -euo pipefail
cd "$(dirname "$0")/.."
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
python -m pipeline.agenda || echo "The video list was not updated."
git add -A data VIDEOS.md
git diff --cached --quiet && { echo "Register unchanged."; exit 0; }
git commit -qm "$1"
for i in 1 2 3 4 5; do
  git push -q && exit 0
  sleep $((i * 4))
  git pull -q --rebase
done
echo "Could not save the register." >&2
exit 1
