#!/bin/sh
# Commit the given paths (those that exist) to main and push, rebasing on concurrent updates.
set -e
msg="$1"; shift
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for p in "$@"; do [ -e "$p" ] && git add -A -- "$p"; done
if git diff --cached --quiet; then echo "nothing to commit"; exit 0; fi
git commit -q -m "$msg"
i=0
until git pull --rebase --autostash -q origin main && git push -q origin HEAD:main; do
  i=$((i + 1)); [ $i -ge 5 ] && exit 1; sleep $((i * 5))
done
echo "pushed: $msg"
