# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Runs inside the offline container of test_packaged_update.py; standard library only.

Plays GitHub on this container's loopback address (``/etc/hosts`` points its names here,
TLS uses a throwaway authority), starts the packaged application the way a user does and
prints one JSON line with what happened.

Usage: update_driver.py WORK_DIR APP MODE [PORT]     MODE: cli, gui or plain
"""

from __future__ import annotations

import http.server
import json
import os
import pty
import select
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

LIMIT = 400.0  # generous: unpacking a one-file executable is slow on a busy machine
ASSETS_HOST = "release-assets.githubusercontent.com"


def serve(work: Path, port: int) -> list[str]:
    """Answer like GitHub: latest release, a redirect per asset, then the asset."""
    requests: list[str] = []
    release = work / "release"
    hosts = json.loads((work / "hosts.json").read_text())

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            name = self.path.rsplit("/", 1)[1]
            if self.path.endswith("/releases/latest"):
                self.answer((work / "latest.json").read_bytes())
            elif "/releases/download/" in self.path:
                self.send_response(302)
                self.send_header("Location", f"{hosts['assets']}/{name}")
                self.end_headers()
            elif (release / name).is_file():
                self.answer((release / name).read_bytes())
            else:
                self.send_error(404)

        def answer(self, body: bytes) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(work / "server.crt", work / "server.private")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return requests


def in_terminal(command: list[str], env: dict[str, str]) -> tuple[int | None, str]:
    """Run on a pseudo-terminal and answer the confirmation with "y"."""
    master, slave = pty.openpty()
    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, env=env)
    os.close(slave)
    output, answered, deadline = "", False, time.monotonic() + LIMIT
    while time.monotonic() < deadline:
        if select.select([master], [], [], 0.2)[0]:
            try:
                data = os.read(master, 4096)
            except OSError:  # Linux reports the closed terminal this way
                break
            output += data.decode("utf-8", "replace")
            if not answered and "[y/N]" in output:
                answered = True
                os.write(master, b"y\n")
        elif process.poll() is not None:
            break
    return process.wait(10), output


def in_window(command: list[str], env: dict[str, str], log: Path) -> tuple[int | None, str]:
    """Run the window; the test build clicks "Check for updates" and answers Yes."""
    with log.open("wb") as handle:
        process = subprocess.Popen(command, stdout=handle, stderr=handle, env=env)
        deadline = time.monotonic() + LIMIT
        while process.poll() is None and time.monotonic() < deadline:
            if "TEST-BUILD stopped" in log.read_text(errors="replace"):
                break  # the update ended with a message; this window stays open
            time.sleep(0.2)
    return process.poll(), log.read_text(errors="replace")


def running(app: Path) -> list[int]:
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if os.readlink(entry / "exe") == str(app):
                    found.append(int(entry.name))
            except OSError:
                continue
    return found


def main(argv: list[str]) -> int:
    work, app, mode = Path(argv[0]), Path(argv[1]), argv[2]
    port = int(argv[3]) if len(argv) > 3 else 443
    requests = serve(work, port)
    env = {**os.environ, "SSL_CERT_FILE": str(work / "authority.crt")}
    code: int | None
    if mode == "cli":
        code, output = in_terminal([str(app), "--update"], env)
    elif mode == "gui":
        env.update(QT_QPA_PLATFORM="offscreen", SEARCHIFY_TEST_BUILD_CLICKS="1")
        code, output = in_window([str(app), "--gui"], env, work / "window.log")
    else:
        code, output = 0, ""
    alive = running(app)
    # A plain "--version" does not confirm a start, so it cannot hide leftovers.
    files = sorted(p.name for p in app.parent.iterdir())
    start = argv[4] if len(argv) > 4 else app.name
    version = subprocess.run(
        [str(app.parent / start), "--version"],
        capture_output=True,
        text=True,
        timeout=LIMIT,
        check=False,
    )
    result = {
        "code": code,
        "output": output,
        "requests": requests,
        "running": alive,
        "files": files,
        "files_after": sorted(p.name for p in app.parent.iterdir()),
        "version": version.stdout.strip(),
        "version_code": version.returncode,
        "version_errors": version.stderr[-500:],
    }
    print(json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
