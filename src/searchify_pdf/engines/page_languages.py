# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Page languages on their way from the sandboxed worker to the application (ADR 0021).

OCRmyPDF writes the text it recognised to a "sidecar" file in the worker's private
temporary folder. The worker judges each page of it (:func:`record`) and leaves only
language codes in a second file there. The application reads that file as untrusted data
(:func:`read_result`); the recognised text itself never leaves the worker's folder.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from searchify_pdf.domain.language_detection import NOT_MEASURED, detect_language

SIDECAR = "searchify-text.txt"
RESULT = "searchify-page-languages.json"
MAX_RESULT_BYTES = 4 * 1024 * 1024
MAX_PAGES = 100_000

# What OCRmyPDF writes for pages without recognition: a run of kept pages, one timed-out page
_KEPT = re.compile(r"\[OCR skipped on page\(s\) (\d{1,6})(?:-(\d{1,6}))?\]")
_GAVE_UP = "[skipped page]"


def judge_pages(sidecar: str) -> list[str]:
    """One value per page, in page order."""
    values: list[str] = []
    for text in sidecar.split("\f"):
        kept = _KEPT.fullmatch(text)
        if kept is not None:
            first, last = int(kept[1]), int(kept[2] or kept[1])
            values += [NOT_MEASURED] * min(last - first + 1, MAX_PAGES)
        else:
            values.append(NOT_MEASURED if text == _GAVE_UP else detect_language(text))
    return values


def record(folder: Path) -> None:
    """Judge the sidecar in ``folder``; a problem costs the report, never the copy."""
    try:
        values = judge_pages((folder / SIDECAR).read_text(encoding="utf-8"))
        (folder / RESULT).write_text(json.dumps(values), encoding="ascii")
    except (OSError, ValueError) as exc:
        print(f"page languages not measured: {exc}")


def read_result(folder: Path) -> tuple[str, ...]:
    """The values the worker left, or nothing when they are missing or malformed.

    Only a regular file of limited size is opened: the worker may have been taken over by
    the document it read. Which values are allowed is checked in
    :func:`searchify_pdf.domain.language_detection.build_report`.
    """
    path = folder / RESULT
    if path.is_symlink() or not path.is_file():
        return ()
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_RESULT_BYTES + 1)
        values = json.loads(data) if len(data) <= MAX_RESULT_BYTES else None
    except (OSError, ValueError, RecursionError):
        return ()
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        return ()
    return tuple(values)
