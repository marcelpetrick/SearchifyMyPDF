#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# build_native_binary.sh — build and smoke-test the one-file executable on Windows or macOS.
#
# Usage: scripts/build_native_binary.sh [OUT_DIR]   (default: dist/binary)
#
# Runs on a GitHub-hosted windows/macos runner (Git Bash on Windows, bash ≥ 4 on macOS)
# after Tesseract was installed by the platform package manager (Chocolatey / Homebrew).
# Linux builds use packaging/linux/build_in_container.sh instead (glibc baseline).
#
# Steps: runtime-only uv sync → pinned tessdata → component inventory → PyInstaller
# (packaging/linux/searchify-pdf.spec, cross-platform) → smoke tests of the *built*
# executable with the system Tesseract hidden from PATH:
#   1. --version and --licenses,
#   2. the GUI (offscreen Qt platform) converts a dropped folder,
#   3. --cli converts a synthetic scan and the copy contains the expected words,
#   4. --check-text rates a correct OCR layer good and a garbled one poor (ADR 0013),
#   5. --store-settings-in-profile writes to this platform's profile folder and the
#      next run uses those settings (ADR 0012),
#   6. --check-update reaches GitHub over TLS with the OS certificate store (ADR 0014),
#   7. a batch of three documents with two workers, in a folder with umlauts, runs in the
#      sandbox layer of this platform, as each worker reports it (ADR 0016),
#   8. --sandbox-status shows which sandbox layer the parsers run in (ADR 0016); on
#      Windows anything but the AppContainer fails the build.
# Writes OUT_DIR/searchify-pdf-VERSION-<os>-<arch>[.exe] plus .components.json and .sha256;
# on macOS also the same application as a bundle, OUT_DIR/searchify-pdf-VERSION-<os>-<arch>.app.zip.
# tests/native checks the built files through the Windows shell, the console and Finder's
# open events (see native.yml).
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
OUT="${1:-dist/binary}"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/searchify_pdf/_version.py)"

case "$(uname -s)" in
    MINGW* | MSYS* | CYGWIN*)
        PLATFORM="windows-x86_64"
        EXT=".exe"
        TESSERACT="${SEARCHIFY_TESSERACT:-/c/Program Files/Tesseract-OCR/tesseract.exe}"
        TESSERACT_NATIVE="$(cygpath -w "${TESSERACT}")"
        ;;
    Darwin)
        PLATFORM="macos-$(uname -m)"
        EXT=""
        TESSERACT="${SEARCHIFY_TESSERACT:-$(command -v tesseract)}"
        TESSERACT_NATIVE="${TESSERACT}"
        ;;
    *)
        echo "use scripts/build_linux_binary.sh on Linux" >&2
        exit 2
        ;;
esac
NAME="searchify-pdf-${VERSION}-${PLATFORM}"
"${TESSERACT}" --version | head -2

WORK="${ROOT_DIR}/build/native"
rm -rf "${WORK}" && mkdir -p "${WORK}/meta" "${OUT}"
uv sync --locked --quiet --no-dev --group build --extra gui
scripts/fetch_tessdata.sh "${WORK}/tessdata"
rm -f "${WORK}"/tessdata/*.part

export SEARCHIFY_TESSERACT="${TESSERACT_NATIVE}"
uv run --no-sync python scripts/generate_inventory.py \
    --tessdata "${WORK}/tessdata" --out "${WORK}/meta/components.json" \
    --licenses-dir "${WORK}/meta/licenses"

export SEARCHIFY_VERSION="${VERSION}" SEARCHIFY_ICON="${WORK}/meta/icon.png"  # macOS bundle
if [[ "${PLATFORM}" == macos-* ]]; then uv run --no-sync python scripts/render_icon.py "${SEARCHIFY_ICON}"; fi

SEARCHIFY_BINARY_NAME="${NAME}" SEARCHIFY_TESSDATA="${WORK}/tessdata" \
SEARCHIFY_INVENTORY="${WORK}/meta/components.json" SEARCHIFY_LICENSES="${WORK}/meta/licenses" \
    uv run --no-sync pyinstaller --noconfirm --clean --log-level WARN \
    --distpath "${WORK}/dist" --workpath "${WORK}/build" packaging/linux/searchify-pdf.spec

BINARY="${OUT}/${NAME}${EXT}"
cp "${WORK}/dist/${NAME}${EXT}" "${BINARY}"
cp "${WORK}/meta/components.json" "${OUT}/${NAME}${EXT}.components.json"
(cd "${OUT}" && sha256sum "${NAME}${EXT}" > "${NAME}${EXT}.sha256")
if [[ "${PLATFORM}" == macos-* ]]; then
    scripts/package_macos_app.sh zip "${WORK}/dist/Searchify PDF.app" "${OUT}/${NAME}.app.zip"
fi
ls -la "${OUT}"

# --- smoke tests of the built executable ---------------------------------------------------
# Hide the system Tesseract so the bundled one must be used.
SMOKE_PATH="/usr/bin:/bin"
if [[ -n "${SYSTEMROOT:-}" ]]; then SMOKE_PATH="/usr/bin:/bin:$(cygpath -u "${SYSTEMROOT}")/System32"; fi
SMOKE="${WORK}/smoke"
mkdir -p "${SMOKE}/app" "${SMOKE}/docs"
cp "${BINARY}" "${SMOKE}/app/"
APP="${SMOKE}/app/${NAME}${EXT}"
# Shown first and checked last (8), so the log has it even if another smoke test fails.
PATH="${SMOKE_PATH}" "${APP}" --sandbox-status 2>&1 | tee "${SMOKE}/sandbox.txt" \
    || echo "sandbox status failed; checked again at the end"
PATH="${SMOKE_PATH}" "${APP}" --version | tee "${SMOKE}/version.txt"
grep -q "${VERSION}" "${SMOKE}/version.txt"
PATH="${SMOKE_PATH}" "${APP}" --licenses | grep -i "tesseract"
uv run --no-sync python -c "
import sys; sys.path.insert(0, '.')
from pathlib import Path
from tests import synthetic
synthetic.scanned_pdf(Path(sys.argv[1]))
" "${SMOKE}/docs/Invoice scan.pdf"
PATH="${SMOKE_PATH}" QT_QPA_PLATFORM=offscreen "${APP}" --gui-smoke-test "${SMOKE}/docs"
PATH="${SMOKE_PATH}" "${APP}" --cli --non-interactive --on-existing-output overwrite \
    "${SMOKE}/docs" | tee "${SMOKE}/cli.txt"
uv run --no-sync python -c "
import sys; sys.path.insert(0, '.')
from pathlib import Path
from tests.textutil import all_text, contains_words
text = all_text(Path(sys.argv[1]))
print(repr(text))
assert contains_words(text, ['Searchable', 'invoice', 'Payment', 'thirty']), text
" "${SMOKE}/docs/Invoice scan_searchable.pdf"

# 4. Existing-text cross-check with the bundled Tesseract.
mkdir -p "${SMOKE}/layers"
uv run --no-sync python -c "
import sys; sys.path.insert(0, '.')
from pathlib import Path
from tests import synthetic
folder = Path(sys.argv[1])
synthetic.ocr_layer_pdf(folder / 'good.pdf')
synthetic.ocr_layer_pdf(folder / 'garbled.pdf', layer_lines=synthetic.GARBLED_LINES)
" "${SMOKE}/layers"
PATH="${SMOKE_PATH}" "${APP}" --check-text "${SMOKE}/layers" | tee "${SMOKE}/check.txt"
grep "good.pdf" "${SMOKE}/check.txt" | grep -q "looks good"
grep "garbled.pdf" "${SMOKE}/check.txt" | grep -q "looks poor"
test "$(find "${SMOKE}/layers" -type f | wc -l)" -eq 2  # nothing written

# 5. Opt-in user-profile settings in the platform's real profile location.
if [[ "${PLATFORM}" == windows-* ]]; then
    PROFILE="${SMOKE}/appdata/Searchify PDF"
    PROFILE_ENV=(APPDATA="$(cygpath -w "${SMOKE}/appdata")")
else
    PROFILE="${SMOKE}/home/Library/Application Support/Searchify PDF"
    PROFILE_ENV=(HOME="${SMOKE}/home")
fi
mkdir -p "${SMOKE}/home" "${SMOKE}/appdata" "${SMOKE}/profiled"
env PATH="${SMOKE_PATH}" "${PROFILE_ENV[@]}" "${APP}" --store-settings-in-profile --suffix _ocr
grep -q '"output_suffix": "_ocr"' "${PROFILE}/searchify-pdf.settings.json"
test ! -e "${SMOKE}/app/searchify-pdf.settings.json"
cp "${SMOKE}/docs/Invoice scan.pdf" "${SMOKE}/profiled/scan.pdf"
env PATH="${SMOKE_PATH}" "${PROFILE_ENV[@]}" "${APP}" --cli --non-interactive "${SMOKE}/profiled"
test -f "${SMOKE}/profiled/scan_ocr.pdf"

# 6. Update check: TLS verification in the frozen executable against the real endpoint.
#    A GitHub rate limit (HTTP 403/429) still proves the TLS handshake worked.
if ! PATH="${SMOKE_PATH}" "${APP}" --check-update | tee "${SMOKE}/update.txt"; then
    grep -Eq "HTTP Error (403|429)" "${SMOKE}/update.txt"
    echo "update check rate-limited; TLS handshake succeeded"
fi
grep -Eq "is the latest version|is available|HTTP Error (403|429)" "${SMOKE}/update.txt"

# 7. The layer a real batch used. Each worker takes it from its own token and the
#    application logs it with the worker's end; two must have run at the same time.
if [[ "${PLATFORM}" == windows-* ]]; then LAYER="appcontainer"; else LAYER="seatbelt"; fi
uv run --no-sync python -c "
import sys; sys.path.insert(0, '.')
from pathlib import Path
from tests import synthetic
folder = Path(sys.argv[1]) / 'Vertr\u00e4ge' / 'Kunde \u00c4 \u00d6'
folder.mkdir(parents=True)
for name in ('Rechnung \u00fc.pdf', 'zwei.pdf', 'drei.pdf'):
    synthetic.scanned_pdf(folder / name, (synthetic.GERMAN_LINES,))
" "${SMOKE}/batch"
batch_status=0
PATH="${SMOKE_PATH}" SEARCHIFY_PDF_LOG=info "${APP}" --cli --non-interactive --jobs 2 \
    "${SMOKE}/batch" 2>&1 | tr -d '\r' | tee "${SMOKE}/batch.txt" || batch_status=$?
uv run --no-sync python -c "
import sys; sys.path.insert(0, '.')
from pathlib import Path
from tests.textutil import all_text, contains_words
copies = sorted(Path(sys.argv[1]).rglob('*_searchable.pdf'))
assert len(copies) == 3, copies
for copy in copies:
    assert contains_words(all_text(copy), ['Rechnung', 'Vertrag']), ascii(copy)
" "${SMOKE}/batch"
test "${batch_status}" -eq 0
test "$(grep -c "OCR worker .* ended with 0: sandbox: ${LAYER}" "${SMOKE}/batch.txt")" -eq 3
test "$(grep -c "OCR worker .* ended" "${SMOKE}/batch.txt")" -eq 3  # and none in another layer
awk '/OCR worker .* started/ { if (++now > most) most = now }
     /OCR worker .* ended/ { now-- }
     END { print "workers at the same time: " most; exit most != 2 }' "${SMOKE}/batch.txt"
if [[ "${PLATFORM}" == windows-* ]]; then
    grep -q "PDF service started in appcontainer" "${SMOKE}/batch.txt"
    test "$(grep -c "PDF service started in no container" "${SMOKE}/batch.txt")" -eq 0
fi

# 8. The sandbox status from the start: layer of the packaged parsers, what they could do
#    and what was refused.
grep -q "OCR worker: sandbox: ${LAYER}" "${SMOKE}/sandbox.txt"
grep -q "PDF service: sandbox: ${LAYER}" "${SMOKE}/sandbox.txt"
grep -q "read other file: PermissionError" "${SMOKE}/sandbox.txt"
grep -q "  languages: ok" "${SMOKE}/sandbox.txt"
grep -q "  ocr: ok" "${SMOKE}/sandbox.txt"
grep -q "  connection from the worker: none arrived" "${SMOKE}/sandbox.txt"
echo "native build ${NAME}${EXT}: smoke tests passed"
