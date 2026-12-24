# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
# Replaces the contributed lxml hook, which requests every submodule, including the ones
# searchify-pdf.spec excludes (one "Hidden import not found" warning each).
from PyInstaller.utils.hooks import collect_submodules

EXCLUDED = ("lxml.html", "lxml.objectify")

hiddenimports = collect_submodules("lxml", filter=lambda name: not name.startswith(EXCLUDED))
