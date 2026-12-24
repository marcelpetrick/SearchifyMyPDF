#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Download the language packs that the OCR quality tests need (ADR 0018).

Usage::

    scripts/fetch_test_languages.py [HOME]        # default: .cache/language-packs

Uses the application's own catalogue, downloader and store, so every file is pinned and
verified, and packs that are already cached are not downloaded again. They are kept apart
from ``.cache/tessdata``, whose content is bundled into the executable. Without a generated
catalogue nothing can be fetched: that is reported, and is an error in CI.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.language_samples import PACK_HOME, SAMPLES  # noqa: E402

from searchify_pdf.domain.languages import Catalog, PackError  # noqa: E402
from searchify_pdf.platform.pack_download import download  # noqa: E402
from searchify_pdf.storage.language_packs import LanguagePackStore  # noqa: E402

ATTEMPTS = 3


def fetch(catalog: Catalog, code: str) -> bytes:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return download(catalog, code, threading.Event())
        except PackError as exc:
            print(f"{code}: attempt {attempt} failed: {exc}", file=sys.stderr)
            if exc.code != "download_failed" or attempt == ATTEMPTS:
                raise
    raise AssertionError("unreachable")


def main(argv: list[str]) -> int:
    store = LanguagePackStore(Path(argv[0]) if argv else PACK_HOME)
    if not store.catalog.packs:
        print("no catalogue yet: run scripts/generate_language_catalog.py; nothing fetched")
        return 1 if os.environ.get("CI") else 0
    try:
        for code in SAMPLES:
            if code in store.installed():
                try:
                    store.read(code)
                    continue
                except PackError:
                    print(f"{code}: cached file is damaged, fetching it again")
            store.install(code, fetch(store.catalog, code))
            print(f"{code}: fetched and verified")
    except PackError as exc:
        print(f"language packs not complete: {exc}", file=sys.stderr)
        return 1
    print(f"language packs ready in {store.directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
