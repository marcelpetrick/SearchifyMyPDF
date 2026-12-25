# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Installed OCR language packs beside the settings file (ADR 0018).

The folder follows the settings (ADR 0008, 0012): next to the application, or in the user
profile after the explicit opt-in. A pack is checked against the catalogue *before* it is
published atomically, and again every time it is read, so a damaged or exchanged file is
never handed to Tesseract.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Container
from pathlib import Path

from searchify_pdf.domain.languages import Catalog, PackError, load_catalog
from searchify_pdf.storage.atomic import atomic_write_bytes, classify_os_error

FOLDER_NAME = "searchify-pdf.languages"
STALE_TEMP_SECONDS = 3600.0


def _read_bounded(path: Path, limit: int) -> bytes:
    try:
        with path.open("rb") as handle:
            return handle.read(limit + 1)
    except OSError as exc:
        raise PackError("unreadable", str(exc)) from exc


class LanguagePackStore:
    def __init__(self, home: Path, catalog: Catalog | None = None) -> None:
        self.directory = home / FOLDER_NAME
        self.catalog = load_catalog() if catalog is None else catalog

    def path(self, code: str) -> Path:
        """Only ever a catalogued name, so ``code`` can't lead out of the folder."""
        return self.directory / f"{self.catalog.pack(code).code}.traineddata"

    def installed(self) -> tuple[str, ...]:
        return tuple(sorted(code for code in self.catalog.packs if self.path(code).is_file()))

    def read(self, code: str) -> bytes:
        """The verified content of an installed pack."""
        pack = self.catalog.packs.get(code)
        if pack is None or not self.path(code).is_file():
            raise PackError("not_installed", code)
        data = _read_bounded(self.path(code), pack.size)
        if not pack.matches(data):
            raise PackError("checksum_mismatch", code)
        return data

    def install(self, code: str, data: bytes) -> None:
        """Publish ``data`` as ``code`` if it is exactly the catalogued file."""
        if not self.catalog.pack(code).matches(data):
            raise PackError("checksum_mismatch", code)
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._remove_stale_temporaries()
            atomic_write_bytes(self.path(code), data)
        except OSError as exc:
            raise PackError(classify_os_error(exc), str(self.directory)) from exc

    def install_file(self, source: Path, builtin: Container[str] = ()) -> str:
        """Install a local file (offline use); return the language it turned out to be.

        A language in ``builtin`` needs no pack and is refused.
        """
        largest = max((pack.size for pack in self.catalog.packs.values()), default=0)
        data = _read_bounded(source, largest)
        pack = self.catalog.identify(data)
        if pack is None:
            raise PackError("unknown_file", source.name)
        if pack.code in builtin:
            raise PackError("built_in", pack.code)
        self.install(pack.code, data)
        return pack.code

    def remove(self, code: str) -> None:
        try:
            self.path(code).unlink()
        except FileNotFoundError:
            raise PackError("not_installed", code) from None
        except OSError as exc:
            raise PackError(classify_os_error(exc), str(self.directory)) from exc

    def adopt(self, other: LanguagePackStore) -> None:
        """Copy the packs of ``other`` that are missing here (the settings folder moved).

        One that cannot be copied does not hold back the others; the first problem is
        raised at the end.
        """
        problem: PackError | None = None
        for code in other.installed():
            if code in self.installed():
                continue
            try:
                self.install(code, other.read(code))
            except PackError as exc:
                problem = problem or exc
        if problem is not None:
            raise problem

    def _remove_stale_temporaries(self) -> None:
        """Leftovers of a write that was killed; recent ones may belong to another window."""
        for leftover in self.directory.glob(".*.traineddata.*.tmp"):
            with contextlib.suppress(OSError):
                if time.time() - leftover.stat().st_mtime > STALE_TEMP_SECONDS:
                    leftover.unlink()
