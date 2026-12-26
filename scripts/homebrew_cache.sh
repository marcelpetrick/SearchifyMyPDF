#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# homebrew_cache.sh — reuse the Homebrew packages that an Intel Mac has to compile.
#
# Usage: scripts/homebrew_cache.sh key FORMULA...             print "key=" and "libraries="
#        scripts/homebrew_cache.sh install ARCHIVE FORMULA... unpack, bring up to date, pack
#
# Homebrew has no Intel packages any more, so a runner compiles them for about an hour.
# "key" hashes the current version of every formula and of everything it needs, so a new
# version (an OpenSSL fix, say) never meets an old archive under the same key. "libraries"
# names the OpenSSL and qpdf versions that Python packages are compiled against.
# "install" unpacks ARCHIVE if it exists and has Homebrew link its packages, upgrades what is
# outdated, installs what is missing and packs every package that is new on this runner.
set -euo pipefail
export HOMEBREW_NO_AUTO_UPDATE=1  # "key" updates once, so key and packages agree
brew() { env -u GITHUB_ACTIONS brew "$@"; }  # its hints are no findings about this project
ACTION="${1:?key or install}"
shift

case "${ACTION}" in
    key)
        brew update --quiet >&2
        needed="$(brew deps --union --include-build "$@")"
        # shellcheck disable=SC2086  # one word per formula
        versions="$(brew info --json=v2 --formula "$@" ${needed} \
            | jq -r '.formulae[] | "\(.name) \(.versions.stable)_\(.revision)"' | sort -u)"
        echo "${versions}" >&2
        echo "key=$(echo "${versions}" | shasum -a 256 | cut -c1-16)"
        echo "libraries=$(echo "${versions}" | grep -E '^(openssl@|qpdf )' | tr -c 'a-z0-9._\n' '-' | paste -sd- -)"
        ;;
    install)
        ARCHIVE="${1:?archive}"
        shift
        PREFIX="$(brew --prefix)"
        MARKER="$(mktemp)"
        sleep 1  # files of the same second as the marker would not count as newer
        if [[ -f "${ARCHIVE}" ]]; then
            packed="$(tar -tzf "${ARCHIVE}" | sed -n 's|^\./Cellar/\([^/]*\)/.*|\1|p' | sort -u)"
            for formula in ${packed}; do
                if [[ -d "${PREFIX}/Cellar/${formula}" ]]; then brew unlink "${formula}"; fi
            done
            tar -C "${PREFIX}" -xpzf "${ARCHIVE}" ./Cellar ./opt
            # shellcheck disable=SC2086  # one word per formula
            for formula in $(brew info --json=v2 --formula ${packed} \
                | jq -r '.formulae[] | select(.keg_only | not) | .name'); do
                brew link --overwrite "${formula}"
            done
        fi
        # Also without an archive: the runner image brings older versions of some packages.
        needed="$(brew deps --union --include-build "$@")"
        outdated="$(brew outdated --formula --quiet | grep -Fx "$(printf '%s\n' "$@" "${needed}")" || true)"
        # shellcheck disable=SC2086
        if [[ -n "${outdated}" ]]; then brew upgrade --formula ${outdated}; fi
        for formula in "$@"; do
            brew list --versions --formula "${formula}" || brew install --formula "${formula}"
        done
        mkdir -p "$(dirname "${ARCHIVE}")"
        (cd "${PREFIX}" && find ./Cellar ./opt \( -type f -o -type l \) \
            -newercm "${MARKER}" -print0) > "${MARKER}.files"
        tar -C "${PREFIX}" --null -T "${MARKER}.files" -czf "${ARCHIVE}.new"
        mv "${ARCHIVE}.new" "${ARCHIVE}"
        ls -l "${ARCHIVE}"
        ;;
    *)
        echo "unknown action: ${ACTION}" >&2
        exit 2
        ;;
esac
