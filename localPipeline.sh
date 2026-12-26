#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# localPipeline.sh — the single quality gate for Searchify PDF.
#
# GitHub Actions call this same script, so a local pass predicts a CI pass.
#
# Usage: ./localPipeline.sh [options]
#   --fast          only sync, format, lint, types and unit tests (no OCR/UI/package)
#   --no-package    skip the PyInstaller binary build and packaged E2E test
#   --no-docker     skip the Docker image build and smoke test
#   --package-only  only sync, language data, wheel, binary, packaged E2E and Docker
#   --mutation      additionally run the mutation-testing baseline (slow)
#   -h, --help      show this help
#
# Tests run in TEST_WORKERS parallel processes (default 4; 1 = one after another).
#
# Stages (each prints PASS/FAIL; the script exits non-zero if any stage fails):
#   1. sync        uv sync --locked (exact dependency lock)
#   2. tessdata    fetch pinned eng/deu/osd language data (scripts/fetch_tessdata.sh)
#   3. languages   fetch the packs of the OCR quality tests (scripts/fetch_test_languages.py)
#   4. format      black --check
#   5. lint        ruff check
#   6. types       mypy --strict
#   7. headers     SPDX/copyright header check (scripts/check_headers.py)
#   8. tests       pytest unit + integration (real OCR) + UI (offscreen) with coverage
#   9. coverage    statement AND branch coverage >= 99% (scripts/check_coverage.py)
#  10. wheel       build sdist + wheel
#  11. binary      PyInstaller one-file Linux executable (scripts/build_linux_binary.sh)
#  12. size        executable within its size budget (scripts/check_binary_size.py)
#  13. e2e         run the packaged binary in clean containers (scripts/e2e_packaged.sh)
#  14. docker      build the CLI image and run its E2E tests (scripts/docker_smoke.sh)
#  15. mutation    mutmut baseline (only with --mutation)
#
# Reports land in reports/ (coverage HTML/JSON, junit XML, logs).
set -uo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${ROOT_DIR}"
REPORTS="${ROOT_DIR}/reports"
FAST=false
PACKAGE=true
DOCKER=true
MUTATION=false
CHECKS=true
TEST_WORKERS="${TEST_WORKERS:-4}"

usage() { sed -n '5,34p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --fast) FAST=true; PACKAGE=false; DOCKER=false ;;
        --no-package) PACKAGE=false ;;
        --no-docker) DOCKER=false ;;
        --package-only) CHECKS=false ;;
        --mutation) MUTATION=true ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage; exit 2 ;;
    esac
    shift
done

mkdir -p "${REPORTS}"
declare -a SUMMARY=()
FAILED=0

stage() {
    local name="$1"; shift
    local log="${REPORTS}/${name}.log"
    local start=${SECONDS}
    printf '\n=== %s ===\n' "${name}"
    if "$@" 2>&1 | tee "${log}"; then
        SUMMARY+=("PASS  ${name} ($((SECONDS - start))s)")
    else
        SUMMARY+=("FAIL  ${name} ($((SECONDS - start))s) — see ${log}")
        FAILED=1
    fi
}

skip() { SUMMARY+=("SKIP  $1"); }

export TESSDATA_PREFIX="${ROOT_DIR}/.cache/tessdata"
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}"
RUN="uv run --locked --no-sync"

stage sync uv sync --locked
stage tessdata scripts/fetch_tessdata.sh "${TESSDATA_PREFIX}"
if ${FAST} || ! ${CHECKS}; then
    skip "languages"
else
    stage languages ${RUN} python scripts/fetch_test_languages.py
fi
if ${CHECKS}; then
    stage format ${RUN} black --check src tests scripts
    stage lint ${RUN} ruff check src tests scripts
    stage types ${RUN} mypy
    stage headers ${RUN} python scripts/check_headers.py
else
    skip "format"; skip "lint"; skip "types"; skip "headers"
fi

run_tests() {
    rm -f .coverage .coverage.* coverage.json
    local selection=()
    if ${FAST}; then selection=(tests/unit); fi
    ${RUN} coverage run -m pytest -m "not e2e" -n "${TEST_WORKERS}" --dist worksteal \
        --junitxml="${REPORTS}/junit.xml" "${selection[@]}" \
        && ${RUN} coverage combine -q \
        && ${RUN} coverage report \
        && ${RUN} coverage json -q -o coverage.json \
        && ${RUN} coverage html -q -d "${REPORTS}/htmlcov"
}
if ${CHECKS}; then stage tests run_tests; else skip "tests"; fi
if ! ${CHECKS}; then
    skip "coverage"
elif ${FAST}; then
    skip "coverage (fast mode measures unit tests only)"
else
    stage coverage ${RUN} python scripts/check_coverage.py --json coverage.json --min 99 --target 99
fi

if ${FAST}; then
    skip wheel
else
    stage wheel bash -c "rm -rf dist && uv build --out-dir dist"
fi

if ${PACKAGE}; then
    stage binary scripts/build_linux_binary.sh
    stage size bash -c '${0} python scripts/check_binary_size.py --budget-mb 95 \
        "$(ls -t dist/binary/searchify-pdf-*-linux-x86_64 2>/dev/null | head -1)"' "${RUN}"
    stage e2e scripts/e2e_packaged.sh
else
    skip "binary"; skip "size"; skip "e2e"
fi

if ${DOCKER}; then
    stage docker scripts/docker_smoke.sh
else
    skip docker
fi

if ${MUTATION}; then
    stage mutation scripts/run_mutation.sh
else
    skip "mutation (use --mutation)"
fi

printf '\n=== summary ===\n'
printf '%s\n' "${SUMMARY[@]}"
if [[ ${FAILED} -ne 0 ]]; then
    echo "PIPELINE FAILED"
    exit 1
fi
echo "PIPELINE GREEN"
