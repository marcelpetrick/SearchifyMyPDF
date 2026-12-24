# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Wrappers that keep a test's signals inside the processes it started.

Signal 0 only probes for existence and stays allowed.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

Send = Callable[[int, int], None]


def guarded_kill(send: Send) -> Send:
    def kill(pid: int, signum: int) -> None:
        if signum != 0 and pid <= 1:
            pytest.fail(f"refused kill({pid}, {signum})")
        send(pid, signum)

    return kill


def guarded_killpg(send: Send, own_group: Callable[[], int]) -> Send:
    def killpg(pgid: int, signum: int) -> None:
        if signum != 0 and (pgid <= 1 or pgid == own_group()):
            pytest.fail(f"refused killpg({pgid}, {signum})")
        send(pgid, signum)

    return killpg
