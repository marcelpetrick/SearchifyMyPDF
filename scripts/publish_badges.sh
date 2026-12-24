#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# publish_badges.sh — put badge data files on the "badges" branch, which the README reads.
#
# Usage: scripts/publish_badges.sh DIR [REMOTE]     (DIR from scripts/badge_data.py)
#
# Used by CI after a green run on main. The branch has its own history and holds nothing but
# the data files: main gets no extra commit and no workflow starts. Two workflows may publish
# at the same time, so a rejected push is repeated on top of the newer state.
set -euo pipefail
SOURCE="$(cd "$1" && pwd)"
REMOTE="${2:-origin}"
cd "$(dirname "${BASH_SOURCE[0]}")/.."
BRANCH=badges
WORK="$(mktemp -d)"
trap 'git worktree remove --force "${WORK}/tree" 2>/dev/null || true; rm -rf "${WORK}"' EXIT
export GIT_AUTHOR_NAME="github-actions[bot]" GIT_COMMITTER_NAME="github-actions[bot]"
export GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com"
export GIT_COMMITTER_EMAIL="${GIT_AUTHOR_EMAIL}"

for attempt in 1 2 3 4 5; do
    if [[ -n "$(git ls-remote "${REMOTE}" "refs/heads/${BRANCH}")" ]]; then
        git fetch --quiet --depth 1 "${REMOTE}" "refs/heads/${BRANCH}"
        base="$(git rev-parse FETCH_HEAD)"
    else
        base="$(git commit-tree "$(git mktree </dev/null)" -m "chore: start the badge data")"
    fi
    git worktree remove --force "${WORK}/tree" 2>/dev/null || true
    git worktree add --quiet --detach "${WORK}/tree" "${base}"
    cp "${SOURCE}"/*.json "${WORK}/tree/"
    git -C "${WORK}/tree" add --all
    if git -C "${WORK}/tree" diff --cached --quiet; then
        echo "badges are up to date"
        exit 0
    fi
    git -C "${WORK}/tree" commit --quiet -m "chore: badge data of $(git rev-parse --short HEAD)"
    if git -C "${WORK}/tree" push --quiet "${REMOTE}" "HEAD:refs/heads/${BRANCH}"; then
        echo "badges published"
        exit 0
    fi
    echo "attempt ${attempt}: the branch moved, trying again" >&2
    sleep "${attempt}"
done
echo "could not publish the badges" >&2
exit 1
