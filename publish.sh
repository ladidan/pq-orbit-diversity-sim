#!/bin/sh
# Refresh the public snapshot and publish only the tested HTML.
set -eu
cd "$(dirname "$0")"
if [ "$(git branch --show-current)" != main ] || [ -n "$(git status --porcelain)" ]; then
    echo "Switch to main and commit or set aside local edits before publishing." >&2
    exit 1
fi
git fetch origin main
if [ "$(git rev-parse HEAD)" != "$(git rev-parse FETCH_HEAD)" ]; then
    echo "Local main and GitHub differ. Sync them before publishing." >&2
    exit 1
fi
python3 -I build.py --check-spec --max-age-days 4
python3 -m unittest -q
cp index.html docs/index.html
if git diff --quiet -- docs/index.html; then
    echo "The published snapshot is already current."
    exit 0
fi
git add -- docs/index.html
git commit -m "Refresh public pq-orbit snapshot" -- docs/index.html
git push origin main
