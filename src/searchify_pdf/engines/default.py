# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The one place that names the engine used by the CLI and the UI (ADR 0020)."""

from __future__ import annotations

from searchify_pdf.engines.base import OcrEngine
from searchify_pdf.storage.language_packs import LanguagePackStore
from searchify_pdf.storage.settings_location import current_settings_home


def default_engine(packs: LanguagePackStore | None = None) -> OcrEngine:
    """The engine with the language packs in ``packs``, else those beside the settings."""
    from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine

    return OcrmypdfEngine(packs=packs or LanguagePackStore(current_settings_home().directory))
