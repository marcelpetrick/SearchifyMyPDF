#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# verify_update_signature.sh — check SHA256SUMS.sig the way the self-update does.
#
# Usage: scripts/verify_update_signature.sh RELEASE_DIR [KEYS_FILE]
#
# Succeeds when one of the public keys built into the app (KEYS_FILE, default
# src/searchify_pdf/updater/keys.py) made the Ed25519 signature RELEASE_DIR/SHA256SUMS.sig
# over RELEASE_DIR/SHA256SUMS. Needs OpenSSL 3.
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RELEASE="${1:?release dir}"
KEYS_FILE="${2:-${ROOT_DIR}/src/searchify_pdf/updater/keys.py}"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

# Quoted 32-byte base64 values on lines that are not comments.
mapfile -t KEYS < <(grep -v '^[[:space:]]*#' "${KEYS_FILE}" \
    | grep -oE '"[A-Za-z0-9+/]{43}="' | tr -d '"' || true)
for key in "${KEYS[@]}"; do
    # DER header of an Ed25519 SubjectPublicKeyInfo (RFC 8410), then the raw key.
    {
        printf '\x30\x2a\x30\x05\x06\x03\x2b\x65\x70\x03\x21\x00'
        printf '%s' "${key}" | base64 -d
    } > "${WORK}/public.der"
    if openssl pkeyutl -verify -rawin -pubin -keyform DER -inkey "${WORK}/public.der" \
        -in "${RELEASE}/SHA256SUMS" -sigfile "${RELEASE}/SHA256SUMS.sig" >/dev/null 2>&1; then
        echo "SHA256SUMS.sig: valid, key ${key}"
        exit 0
    fi
done
echo "SHA256SUMS.sig: not made by any of the ${#KEYS[@]} public keys in ${KEYS_FILE}" >&2
exit 1
