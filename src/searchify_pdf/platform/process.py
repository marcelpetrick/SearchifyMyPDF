# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Keep console signals away from the application's own child processes.

Windows sends Ctrl+C and Ctrl+Break to *every* process attached to the console. The OCR
worker, Tesseract and the PDF service would die at the same moment as the application
hears about it, and their documents would be reported as failed instead of cancelled.
With a console of their own (one without a window) only the application gets the key
press and ends its children itself. POSIX uses a session per worker for the same purpose.
"""

from __future__ import annotations

import os

CREATE_NO_WINDOW = 0x08000000  # subprocess.CREATE_NO_WINDOW exists on Windows only


def own_console_flags(os_name: str = os.name) -> int:
    """``creationflags`` for a child that must not receive the user's Ctrl+C/Ctrl+Break."""
    return CREATE_NO_WINDOW if os_name == "nt" else 0
