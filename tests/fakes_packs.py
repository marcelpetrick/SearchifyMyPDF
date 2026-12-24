# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Small synthetic language packs: no network, no real models."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

from searchify_pdf.domain.languages import Catalog

BASE_URL = "https://packs.invalid/4.1.0"
MODELS = {"fra": b"french model", "ell": b"greek model!", "chi_sim": b"chinese model data"}


def catalog_of(models: Mapping[str, bytes] = MODELS, base_url: str = BASE_URL) -> Catalog:
    entries = {code: (len(d), hashlib.sha256(d).hexdigest()) for code, d in models.items()}
    return Catalog.build(base_url, entries)
