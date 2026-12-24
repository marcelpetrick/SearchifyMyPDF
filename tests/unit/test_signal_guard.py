# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The guard itself, always with a recorder in place of the real kill calls."""

import pytest

from tests.signal_guard import guarded_kill, guarded_killpg


@pytest.mark.parametrize("pid", [-5, -1, 0, 1])
def test_low_pids_are_refused(pid: int) -> None:
    sent: list[tuple[int, int]] = []
    for send in (
        guarded_kill(lambda *call: sent.append(call)),
        guarded_killpg(lambda *call: sent.append(call), own_group=lambda: 4000),
    ):
        with pytest.raises(pytest.fail.Exception, match="refused"):
            send(pid, 15)
    assert sent == []


def test_own_group_is_refused() -> None:
    sent: list[tuple[int, int]] = []
    send = guarded_killpg(lambda *call: sent.append(call), own_group=lambda: 4000)
    with pytest.raises(pytest.fail.Exception, match="refused"):
        send(4000, 15)
    assert sent == []


def test_other_targets_and_probes_pass_through() -> None:
    sent: list[tuple[int, int]] = []
    kill = guarded_kill(lambda *call: sent.append(call))
    killpg = guarded_killpg(lambda *call: sent.append(call), own_group=lambda: 4000)
    kill(4242, 15)
    kill(1, 0)
    killpg(4242, 9)
    killpg(4000, 0)
    assert sent == [(4242, 15), (1, 0), (4242, 9), (4000, 0)]
