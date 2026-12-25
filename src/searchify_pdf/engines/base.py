# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Small, typed OCR engine interface so further engines can be added later (VISION §9)."""

from __future__ import annotations

import dataclasses
import enum
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.text_quality import TextQuality

if TYPE_CHECKING:
    from searchify_pdf.engines.pdf_inspect import PdfInfo

TextChecker = Callable[[Path, "PdfInfo"], TextQuality]


class OcrMode(enum.StrEnum):
    PRESERVE_TEXT = "preserve_text"  # keep pages that have text, OCR image-only pages
    REDO_OCR = "redo_ocr"  # replace the old invisible OCR layer, keep visible/vector content


@dataclasses.dataclass(frozen=True, slots=True)
class EngineRequest:
    source: Path
    output: Path
    languages: tuple[str, ...]
    mode: OcrMode
    deskew: bool = False
    rotate_pages: bool = False
    page_jobs: int = 1
    timeout_seconds: float = 1800.0
    detect_languages: bool = False  # also judge the language of every recognised page (#4)


@dataclasses.dataclass(frozen=True, slots=True)
class EngineResult:
    ok: bool
    reason: Reason = Reason.OK
    detail: str = ""
    notes: tuple[Reason, ...] = ()
    page_languages: tuple[str, ...] = ()  # untrusted, see domain/language_detection.py


@dataclasses.dataclass(frozen=True, slots=True)
class EngineCapabilities:
    name: str
    version: str
    available_languages: tuple[str, ...]  # built in or installed as a pack
    builtin_languages: tuple[str, ...]  # usable without any pack
    supports_redo: bool
    redo_supports_deskew: bool


class LanguagePacks(Protocol):
    """Installed language packs, as far as an engine needs them (ADR 0018)."""

    def installed(self) -> tuple[str, ...]: ...

    def read(self, code: str) -> bytes:
        """Verified model data; raises :class:`~searchify_pdf.domain.languages.PackError`."""
        ...


class OcrEngine(Protocol):
    """What the workflow, the CLI and the UI need from an engine (ADR 0020).

    The workflow does not look at :class:`EngineCapabilities`: ``run`` itself answers a
    request that the engine cannot serve, for example ``Reason.REDO_UNSUPPORTED``.
    """

    name: str

    def capabilities(self) -> EngineCapabilities: ...

    def readiness_problem(self, languages: tuple[str, ...]) -> tuple[Reason, str] | None:
        """``None`` when the engine can run with ``languages``; otherwise a reason."""
        ...

    def run(self, request: EngineRequest, cancel: threading.Event) -> EngineResult:
        """Write the searchable copy to ``request.output``; ends soon after ``cancel``."""
        ...

    def text_checker(self, languages: tuple[str, ...]) -> TextChecker | None:
        """Cross-checks existing text layers (#6); None when the engine cannot."""
        ...
