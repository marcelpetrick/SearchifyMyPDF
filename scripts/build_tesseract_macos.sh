#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# build_tesseract_macos.sh — build Tesseract from source where Homebrew has no bottle (Intel).
#
# Usage: scripts/build_tesseract_macos.sh PREFIX
#
# Homebrew no longer builds packages for Intel Macs, and its formula would first compile the
# training tools' dependencies. This builds only the tesseract program, from the version and
# checksum pinned for Linux in packaging/linux/Dockerfile.build, with the same features left
# out (libarchive, libcurl, training tools, OpenMP).
# Needs cmake, pkg-config and Leptonica (brew install cmake pkgconf leptonica).
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${1:?install prefix}"
PINS="${ROOT_DIR}/packaging/linux/Dockerfile.build"
VERSION="$(sed -n 's/^ARG TESSERACT_VERSION=//p' "${PINS}")"
SHA256="$(sed -n 's/^ARG TESSERACT_SHA256=//p' "${PINS}")"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
curl -fsSL --retry 5 -o "${WORK}/tesseract.tar.gz" \
    "https://github.com/tesseract-ocr/tesseract/archive/refs/tags/${VERSION}.tar.gz"
echo "${SHA256}  ${WORK}/tesseract.tar.gz" | shasum -a 256 -c -
tar -C "${WORK}" -xzf "${WORK}/tesseract.tar.gz"
cmake -S "${WORK}/tesseract-${VERSION}" -B "${WORK}/build" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="${PREFIX}" \
    -DCMAKE_PREFIX_PATH="$(brew --prefix)" -DCMAKE_OSX_DEPLOYMENT_TARGET=15.0 \
    -DBUILD_SHARED_LIBS=OFF -DBUILD_TRAINING_TOOLS=OFF -DOPENMP_BUILD=OFF \
    -DDISABLE_ARCHIVE=ON -DDISABLE_CURL=ON -DGRAPHICS_DISABLED=ON
cmake --build "${WORK}/build" --parallel "$(sysctl -n hw.ncpu)"
cmake --install "${WORK}/build"
"${PREFIX}/bin/tesseract" --version
