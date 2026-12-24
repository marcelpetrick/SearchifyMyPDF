#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# sign_release.sh — optionally sign the checksums of a prepared release (ADR 0019).
#
# Usage: UPDATE_SIGNING_KEY=<PEM text> scripts/sign_release.sh RELEASE_DIR TAG [KEYS_FILE]
#
# Writes RELEASE_DIR/SHA256SUMS.sig (raw Ed25519 signature over SHA256SUMS), which the
# self-update requires. Does nothing, successfully, when
#   - UPDATE_SIGNING_KEY is empty: the release is published unsigned, as before, or
#   - TAG is not a plain vX.Y.Z: test builds carry the version number of the final release
#     in their file names, so a signature would let them pass as that release.
# Fails when the key does not belong to a public key built into the app, because installed
# versions would reject every update. docs/release-signing.md explains the key handling.
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RELEASE="${1:?release dir}"
TAG="${2-}"
if [[ -z "${UPDATE_SIGNING_KEY:-}" ]]; then
    echo "no update signing key configured: publishing without SHA256SUMS.sig"
    exit 0
fi
if [[ ! "${TAG}" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "'${TAG}' is not a final version tag: not signed"
    exit 0
fi
if ! grep -q "  searchify-pdf-${TAG#v}-" "${RELEASE}/SHA256SUMS"; then
    echo "SHA256SUMS lists no executable of ${TAG}" >&2
    exit 1
fi
umask 077
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
printf '%s\n' "${UPDATE_SIGNING_KEY}" > "${WORK}/key"
unset UPDATE_SIGNING_KEY
openssl pkeyutl -sign -rawin -inkey "${WORK}/key" \
    -in "${RELEASE}/SHA256SUMS" -out "${WORK}/signature"
install -m 644 "${WORK}/signature" "${RELEASE}/SHA256SUMS.sig"
if ! "${ROOT_DIR}/scripts/verify_update_signature.sh" "${RELEASE}" ${3:+"$3"}; then
    rm -f "${RELEASE}/SHA256SUMS.sig"
    exit 1
fi
