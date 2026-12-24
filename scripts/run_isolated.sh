#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# run_isolated.sh — run a command in its own user and PID namespace.
#
# Usage: scripts/run_isolated.sh COMMAND [ARG...]
#
# For mutation testing: a mutant of a kill call must not reach processes outside the
# run. Refuses to run the command when the namespace cannot be created, except on a
# GitHub-hosted runner, which is a throw-away machine.
set -euo pipefail
if [[ $# -eq 0 ]]; then
    echo "usage: $0 COMMAND [ARG...]" >&2
    exit 2
fi
ISOLATE=(unshare --user --map-current-user --pid --fork --kill-child --mount-proc)
if "${ISOLATE[@]}" true 2>/dev/null; then
    exec "${ISOLATE[@]}" "$@"
fi
if [[ "${GITHUB_ACTIONS:-}" == "true" && "${RUNNER_ENVIRONMENT:-}" == "github-hosted" ]]; then
    echo "run_isolated.sh: no user namespace; running directly on the GitHub-hosted runner" >&2
    exec "$@"
fi
echo "run_isolated.sh: refusing to run without process isolation (unshare failed)" >&2
exit 1
