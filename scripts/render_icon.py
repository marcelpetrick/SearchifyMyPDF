# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Render the application's SVG icon as a PNG for the macOS bundle.

Usage: ``python scripts/render_icon.py OUT.png [SIZE]`` (default 1024 pixels). PyInstaller
turns the PNG into the ``.icns`` file. Needs PySide6; works without a display.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from searchify_pdf.platform.desktop import icon_bytes


def render(target: Path, size: int = 1024) -> None:
    renderer = QSvgRenderer(icon_bytes())
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    if not renderer.isValid() or not image.save(str(target), "PNG"):
        raise SystemExit(f"cannot render the icon to {target}")


if __name__ == "__main__":
    application = QGuiApplication(sys.argv[:1])
    render(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 1024)
