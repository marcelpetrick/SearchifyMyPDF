# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""User-triggered self-update: download, verify, swap, restart, roll back (#2, ADR 0019).

Nothing here runs unless the user asked for an update and confirmed it, and nothing here
imports Qt. Without a built-in public key (:mod:`searchify_pdf.updater.keys`) the whole
package is switched off and only the release page is offered (ADR 0014).
"""
