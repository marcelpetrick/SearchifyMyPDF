# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Helpers for the tests that run the *built* application on a Windows or macOS runner."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import psutil


def processes_below(root: Path) -> list[psutil.Process]:
    """Processes whose executable is ``root`` or lies inside it."""
    wanted = root.resolve()
    found = []
    for process in psutil.process_iter():
        with contextlib.suppress(psutil.Error, OSError, ValueError):
            exe = Path(process.exe()).resolve()
            if process.pid > 1 and (exe == wanted or wanted in exe.parents):
                found.append(process)
    return found


def stop(processes: Iterable[psutil.Process]) -> None:
    """Kill leftover copies of the application under test, and nothing else."""
    for process in processes:
        if process.pid > 1:
            with contextlib.suppress(psutil.Error):
                process.kill()


def listing(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


def wait_until(condition: Callable[[], bool], app: Path, folder: Path, seconds: float) -> None:
    """Wait for ``condition``; on timeout stop the application and report what was there."""
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            running = processes_below(app)
            details = [(p.pid, p.name()) for p in running if p.is_running()]
            stop(running)
            raise AssertionError(
                f"timeout after {seconds:.0f} s; processes: {details}; files: {listing(folder)}"
            )
        time.sleep(0.2)
