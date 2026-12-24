# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Press Ctrl+C or Ctrl+Break for a console application (Windows only).

Usage: ``python console_driver.py REPORT EVENT WATCH_DIR COMMAND...``

``GenerateConsoleCtrlEvent`` for a whole console (group 0) also reaches the sender, so the
test starts this driver with a console of its own. It starts COMMAND in that console, waits
until OCR writes a staging file in WATCH_DIR, sends EVENT (0: Ctrl+C, 1: Ctrl+Break) as the
keyboard would, and writes a JSON report.
"""

from __future__ import annotations

import ctypes
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

START_SECONDS = 120
STOP_SECONDS = 90


def main(argv: list[str]) -> int:
    report, event, watch, command = Path(argv[0]), int(argv[1]), Path(argv[2]), argv[3:]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    # A CI shell may have passed on "ignore Ctrl+C"; the application would inherit it.
    kernel32.SetConsoleCtrlHandler(None, False)
    # Survive the event here. Not SIG_IGN: that sets the inheritable flag just cleared.
    signal.signal(signal.SIGINT, lambda *_: None)
    signal.signal(signal.SIGBREAK, lambda *_: None)  # type: ignore[attr-defined]
    log = report.with_suffix(".log")
    result: dict[str, object] = {"sent": False, "code": None, "seconds": None}
    with log.open("wb") as output:
        app = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT
        )
        deadline = time.monotonic() + START_SECONDS
        while app.poll() is None and time.monotonic() < deadline:
            if list(watch.glob("*.searchify-partial")):
                time.sleep(0.5)  # let OCR get going
                started = time.monotonic()
                result["sent"] = bool(kernel32.GenerateConsoleCtrlEvent(event, 0))
                result["error"] = ctypes.get_last_error()  # type: ignore[attr-defined]
                break
            time.sleep(0.05)
        try:
            result["code"] = app.wait(STOP_SECONDS)
            if result["sent"]:
                result["seconds"] = time.monotonic() - started
        except subprocess.TimeoutExpired:
            result["timeout"] = True
            app.kill()
            app.wait()
    result["output"] = log.read_bytes().decode("utf-8", "replace")
    report.write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
