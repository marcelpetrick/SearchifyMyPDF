#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# verify_release.sh — download a GitHub release and check what users will get.
#
# Usage: scripts/verify_release.sh TAG [WORK_DIR]   (needs gh with a token; GITHUB_REPOSITORY
#        or the current repository)
#
# Downloads every asset of TAG, checks SHA256SUMS (and its signature, if there is one), requires an executable for Linux,
# Windows and macOS (Apple silicon, with its application bundle), and runs the Linux
# executable's --version. The Intel macOS build is optional and only reported.
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TAG="${1:?tag}"
WORK="${2:-$(mktemp -d)}"
REPO="${GITHUB_REPOSITORY:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"
rm -rf "${WORK}" && mkdir -p "${WORK}" && cd "${WORK}"
gh release download "${TAG}" --repo "${REPO}"
ls -la
sha256sum -c SHA256SUMS
if [[ -f SHA256SUMS.sig ]]; then "${ROOT_DIR}/scripts/verify_update_signature.sh" "${PWD}"; fi
for platform in linux-x86_64 windows-x86_64.exe macos-arm64 macos-arm64.app.zip; do
    ls searchify-pdf-*-"${platform}" >/dev/null
done
if ! ls searchify-pdf-*-macos-x86_64 searchify-pdf-*-macos-x86_64.app.zip >/dev/null 2>&1; then
    echo "note: this release has no (complete) Intel macOS build"
fi
for archive in searchify-pdf-*.app.zip; do  # the application's own symlinks must survive
    python3 - "${archive}" <<'PY'
import stat, sys, zipfile
infos = zipfile.ZipFile(sys.argv[1]).infolist()
modes = {i.filename: i.external_attr >> 16 for i in infos}
main = "Searchify PDF.app/Contents/MacOS/searchify-pdf"
assert modes.get(main, 0) & stat.S_IXUSR, f"{sys.argv[1]}: {main} missing or not executable"
assert any(stat.S_ISLNK(m) for m in modes.values()), f"{sys.argv[1]}: symbolic links were lost"
print(f"{sys.argv[1]}: application bundle intact")
PY
done
chmod +x searchify-pdf-*-linux-x86_64
./searchify-pdf-*-linux-x86_64 --version
echo "release ${TAG}: all assets verified"
