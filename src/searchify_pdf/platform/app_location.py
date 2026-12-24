# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Locate the real application directory for portable settings (VISION §6.1).

Never the current working directory, a shortcut's directory, or PyInstaller's
temporary extraction directory (``sys._MEIPASS``).
"""

from __future__ import annotations

import os
import platform
import sys
from collections.abc import Mapping
from pathlib import Path

HOME_OVERRIDE = "SEARCHIFY_PDF_HOME"


def app_bundle(executable: str) -> Path | None:
    """The macOS ``.app`` bundle that contains ``executable``, if any."""
    for parent in Path(executable).resolve().parents:
        if parent.suffix == ".app":
            return parent
    return None


def application_directory(
    *,
    env: Mapping[str, str],
    frozen: bool,
    executable: str,
    argv0: str,
) -> Path:
    """Return the folder where settings/statistics files live.

    Order: explicit ``SEARCHIFY_PDF_HOME`` override → AppImage file location →
    frozen executable location (beside a macOS ``.app`` bundle, not inside it) →
    the resolved launcher script location for source installs.
    """
    override = env.get(HOME_OVERRIDE)
    if override:
        return Path(override).expanduser().resolve()
    appimage = env.get("APPIMAGE")
    if appimage:
        return Path(appimage).resolve().parent
    if frozen:
        return (app_bundle(executable) or Path(executable).resolve()).parent
    return Path(argv0).resolve().parent


def current_application_directory() -> Path:
    """:func:`application_directory` for the running process."""
    return application_directory(
        env=os.environ,
        frozen=bool(getattr(sys, "frozen", False)),
        executable=sys.executable,
        argv0=sys.argv[0] if sys.argv and sys.argv[0] else sys.executable,
    )


def profile_directory(*, env: Mapping[str, str], system: str, home: Path) -> Path:
    """The per-user configuration folder used only after an explicit opt-in (ADR 0012).

    Windows ``%APPDATA%\\Searchify PDF``, macOS ``~/Library/Application Support/Searchify
    PDF``, otherwise ``$XDG_CONFIG_HOME/searchify-pdf`` (``~/.config`` when unset or not
    absolute, as the XDG specification requires).
    """
    if system == "Windows":
        appdata = env.get("APPDATA")
        base = Path(appdata) if appdata else home / "AppData" / "Roaming"
        return base / "Searchify PDF"
    if system == "Darwin":
        return home / "Library" / "Application Support" / "Searchify PDF"
    xdg = env.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else home / ".config"
    return base / "searchify-pdf"


def current_profile_directory() -> Path:
    """:func:`profile_directory` for the running process."""
    return profile_directory(env=os.environ, system=platform.system(), home=Path.home())
