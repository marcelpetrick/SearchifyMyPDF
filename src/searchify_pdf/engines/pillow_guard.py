# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Make Pillow's ``ImageMath`` unimportable in the processes that parse documents.

CVE-2026-137940: integer divide or modulo of INT32_MIN by -1 in ``ImageMath`` kills the
process, and no fixed Pillow release exists (docs/maintenance-deferrals.md). Neither
Searchify nor a locked dependency uses the module, so the parser processes refuse it.
"""

from __future__ import annotations

import sys

BLOCKED_MODULES = ("PIL.ImageMath", "PIL._imagingmath")


def block_image_math() -> None:
    """Every later import of :data:`BLOCKED_MODULES` raises ``ImportError``."""
    for name in BLOCKED_MODULES:
        sys.modules[name] = None  # type: ignore[assignment]  # documented import blocker
