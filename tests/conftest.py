# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Shared pytest configuration.

The pipeline exports ``TESSDATA_PREFIX`` pointing at the pinned language data. When it
is not set we fall back to ``.cache/tessdata`` if present, so plain ``pytest`` works too.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from searchify_pdf.engines.pillow_guard import BLOCKED_MODULES
from tests.signal_guard import guarded_kill, guarded_killpg

ROOT = Path(__file__).resolve().parent.parent
LOCAL_TESSDATA = ROOT / ".cache" / "tessdata"
if "TESSDATA_PREFIX" not in os.environ and (LOCAL_TESSDATA / "eng.traineddata").exists():
    os.environ["TESSDATA_PREFIX"] = str(LOCAL_TESSDATA)


@pytest.fixture(autouse=True)
def _guarded_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail a test instead of letting a signal leave the processes it started."""
    if os.name != "posix":
        return
    monkeypatch.setattr(os, "kill", guarded_kill(os.kill))
    monkeypatch.setattr(os, "killpg", guarded_killpg(os.killpg, os.getpgrp))


@pytest.fixture(autouse=True)
def _unblocked_imports() -> Iterator[None]:
    """Tests that run a parser process's ``main`` in-process leave no import blocks behind."""
    yield
    for name in BLOCKED_MODULES:
        if sys.modules.get(name, sys) is None:
            del sys.modules[name]


@pytest.fixture(autouse=True)
def _isolated_app_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Never write settings/statistics into the developer's real application folder."""
    home = tmp_path_factory.mktemp("apphome")
    monkeypatch.setenv("SEARCHIFY_PDF_HOME", str(home))
    return home
