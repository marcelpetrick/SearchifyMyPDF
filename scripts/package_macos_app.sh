#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# package_macos_app.sh — zip the macOS .app; sign and notarize only when credentials exist.
#
# Usage: scripts/package_macos_app.sh zip APP_BUNDLE OUT_ZIP
#            Pack the bundle with ditto (keeps symlinks, permissions and signatures) and
#            write OUT_ZIP.sha256.
#        scripts/package_macos_app.sh import-identity
#            Before the build: put the Developer ID certificate into a temporary keychain
#            and export SEARCHIFY_CODESIGN_IDENTITY for PyInstaller.
#        scripts/package_macos_app.sh notarize APP_BUNDLE OUT_ZIP
#            After the build: submit to Apple, staple the ticket, pack again.
#
# The last two read secrets from the environment and do nothing, successfully, when they are
# empty (docs/owner-decisions.md). They never create certificates or credentials.
#   import-identity: MACOS_CERTIFICATE (base64 .p12), MACOS_CERTIFICATE_PASSWORD,
#                    MACOS_SIGN_IDENTITY ("Developer ID Application: NAME (TEAMID)")
#   notarize:        MACOS_NOTARY_KEY (base64 .p8), MACOS_NOTARY_KEY_ID, MACOS_NOTARY_ISSUER
set -euo pipefail

pack() {
    local app="$1" out="$2"
    rm -f "${out}"
    ditto -c -k --keepParent "${app}" "${out}"
    (cd "$(dirname "${out}")" && shasum -a 256 "$(basename "${out}")" > "$(basename "${out}").sha256")
    echo "packed ${out}"
}

case "${1:-}" in
    zip)
        pack "${2:?app bundle}" "${3:?output zip}"
        ;;
    import-identity)
        if [[ -z "${MACOS_CERTIFICATE:-}" || -z "${MACOS_SIGN_IDENTITY:-}" ]]; then
            echo "no signing certificate configured: the build stays ad-hoc signed"
            exit 0
        fi
        umask 077
        keychain="${RUNNER_TEMP:?}/searchify-signing.keychain-db"
        certificate="${RUNNER_TEMP}/searchify-signing.p12"
        trap 'rm -f "${certificate}"' EXIT
        password="$(uuidgen)"
        printf '%s' "${MACOS_CERTIFICATE}" | base64 --decode > "${certificate}"
        security create-keychain -p "${password}" "${keychain}"
        security set-keychain-settings -lut 7200 "${keychain}"
        security unlock-keychain -p "${password}" "${keychain}"
        security import "${certificate}" -k "${keychain}" -f pkcs12 \
            -P "${MACOS_CERTIFICATE_PASSWORD:-}" -T /usr/bin/codesign
        security set-key-partition-list -S apple-tool:,apple: -s -k "${password}" "${keychain}" >/dev/null
        security list-keychains -d user -s "${keychain}" login.keychain-db
        echo "SEARCHIFY_CODESIGN_IDENTITY=${MACOS_SIGN_IDENTITY}" >> "${GITHUB_ENV:?}"
        ;;
    notarize)
        app="${2:?app bundle}" out="${3:?output zip}"
        if [[ -z "${MACOS_NOTARY_KEY:-}" || -z "${SEARCHIFY_CODESIGN_IDENTITY:-}" ]]; then
            echo "no notarization key or signing identity configured: not notarized"
            exit 0
        fi
        umask 077
        key="${RUNNER_TEMP:?}/searchify-notary.p8"
        trap 'rm -f "${key}"' EXIT
        printf '%s' "${MACOS_NOTARY_KEY}" | base64 --decode > "${key}"
        xcrun notarytool submit "${out}" --key "${key}" --key-id "${MACOS_NOTARY_KEY_ID:?}" \
            --issuer "${MACOS_NOTARY_ISSUER:?}" --wait --timeout 30m
        xcrun stapler staple "${app}"
        umask 022
        pack "${app}" "${out}"
        spctl --assess --type execute --verbose "${app}"
        ;;
    *)
        sed -n '5,25p' "$0" >&2
        exit 2
        ;;
esac
