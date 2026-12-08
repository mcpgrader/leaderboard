#!/bin/sh
# Replace the `data` branch with one orphan commit that holds only data/.
#
#     GITHUB_TOKEN=... sh scripts/push_data.sh CHECKOUT_DIR
#
# CHECKOUT_DIR is a checkout of the data branch (or a fresh `git init -b data` with an `origin` remote on the
# first run) that already holds the new data/ directory. When data/ is identical to the tree of the checked-out
# commit nothing is pushed. Otherwise the branch is force-pushed as a single commit with no parent, so the
# git history of past grades is discarded (docs/ops.md).
set -eu

cd "${1:?usage: push_data.sh CHECKOUT_DIR}"
old_tree="$(git rev-parse -q --verify 'HEAD^{tree}' || true)"
git checkout --quiet --orphan publish
git rm -r -f --cached --quiet . || true
git add -A data
if [ "$(git write-tree)" = "$old_tree" ]; then
  echo "No changes to commit."
  exit 0
fi
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit --quiet -m "data: $(date -u +%Y-%m-%d)"
# `set -u` does not stop a pipeline inside $(...), so check the token here: never push without one.
: "${GITHUB_TOKEN:?GITHUB_TOKEN is not set}"
auth="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)"
git -c "http.extraheader=AUTHORIZATION: basic $auth" push --force origin publish:data
