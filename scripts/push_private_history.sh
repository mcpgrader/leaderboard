#!/bin/sh
# Append the day's private grade history to the `leaderboard-history` branch of the private repository.
#
#     HISTORY_TOKEN=... sh scripts/push_private_history.sh CHECKOUT_DIR
#
# CHECKOUT_DIR is a checkout of that branch (or a fresh `git init -b leaderboard-history` with an `origin` remote
# on the first run) that already holds the new history/ directory. Unlike push_data.sh the branch keeps its git
# history: this makes a normal commit and a normal push. Nothing is pushed when history/ did not change, and
# nothing is printed but counts (docs/ops.md, "Private history").
set -eu

: "${HISTORY_TOKEN:?HISTORY_TOKEN is not set}"
cd "${1:?usage: push_private_history.sh CHECKOUT_DIR}"
git add -A history
if git diff --cached --quiet; then
  echo "No changes to commit."
  exit 0
fi
echo "Private history files changed: $(git diff --cached --name-only | wc -l | tr -d ' ')"
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit --quiet -m "history: $(date -u +%Y-%m-%d)"
auth="$(printf 'x-access-token:%s' "$HISTORY_TOKEN" | base64 -w0)"
if [ "${GITHUB_ACTIONS:-}" = true ]; then echo "::add-mask::$auth"; fi
git -c "http.extraheader=AUTHORIZATION: basic $auth" push --quiet origin HEAD:leaderboard-history
