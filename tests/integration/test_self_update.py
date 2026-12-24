# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Self-update with real processes, a real HTTP server and small stand-in executables.

The stand-ins are scripts that run the real updater code as if they were the packaged
application: version 1.0.0 updates itself, the new version starts, confirms and stays
alive on its own. An interruption is a process that ends abruptly (``os._exit``) between
two file operations.
"""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from searchify_pdf.updater.swap import Layout
from tests.updatekit import Release, new_key

pytestmark = pytest.mark.skipif(os.name == "nt", reason="stand-ins are #! scripts")
SRC = Path(__file__).resolve().parents[2] / "src"

STAND_IN = """#!{python}
import json, os, sys, urllib.request
from pathlib import Path
sys.path[:0] = {path!r}
from searchify_pdf.updater import service, swap
from searchify_pdf.updater.problems import UpdateError

VERSION, MODE, SERVER, KEY = {version!r}, {mode!r}, {server!r}, {key!r}
me = Path(__file__).resolve()
here = service.Installation(me, VERSION, True, "Linux", "x86_64")
log = me.parent / "started.log"

if swap.PREVIOUS in me.name:
    code = service.continue_as_restored(sys.argv[1:], here)
    if code is not None:
        sys.exit(code)
if sys.argv[1:2] != ["--update"]:
    with log.open("a") as handle:
        handle.write(json.dumps([VERSION, sys.argv[1:], os.getpid(), os.getppid(),
                                 os.environ.get("PYINSTALLER_RESET_ENVIRONMENT")]) + "\\n")
    if MODE == "broken":
        sys.exit(3)
    service.confirm_current_start(here)
    sys.exit(0)

crash_at = int(sys.argv[3])
steps = 0
def interrupted(real):
    def call(*args, **kwargs):
        global steps
        if steps == crash_at:
            os._exit(9)
        steps += 1
        return real(*args, **kwargs)
    return call
os.replace, os.link = interrupted(os.replace), interrupted(os.link)

updater = service.SelfUpdater(here, trusted_keys=[KEY], start_seconds=30,
    opener=lambda url: urllib.request.urlopen(SERVER + url.rsplit("/", 1)[1], timeout=10))
try:
    updater.stage(sys.argv[2])
    updater.install(["--after-update"])
except UpdateError as error:
    print(error.problem.value)
    sys.exit(1)
print("installed")
"""


def stand_in(version: str, mode: str = "works", server: str = "", key: str = "") -> bytes:
    return STAND_IN.format(
        python=sys.executable,
        path=[str(SRC), *(p for p in sys.path if p)],
        version=version,
        mode=mode,
        server=server,
        key=key,
    ).encode()


class Site:
    """Serves the files of a release; ``cut`` ends that file's transfer early."""

    def __init__(self) -> None:
        self.release: Release | None = None
        self.cut = ""
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                assert site.release is not None
                name = self.path.removeprefix("/")
                body = site.release.files.get(name)
                if body is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[: len(body) // 2] if name == site.cut else body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def site() -> Iterator[Site]:
    site = Site()
    yield site
    site.server.shutdown()
    site.server.server_close()


def install_old(folder: Path, site: Site, release: Release) -> Path:
    folder.mkdir()
    site.release = release
    app = folder / "searchify-pdf"
    app.write_bytes(stand_in("1.0.0", server=site.url, key=release.public))
    app.chmod(0o755)
    (folder / "searchify-pdf.settings.json").write_text('{"mine": 1}')
    return app


def run(app: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    return subprocess.run(
        [str(app), *args], capture_output=True, text=True, timeout=60, check=False, env=env
    )


def update(app: Path, crash_at: int = -1) -> subprocess.CompletedProcess[str]:
    return run(app, "--update", "1.1.0", str(crash_at))


def starts(app: Path) -> list[list[object]]:
    log = app.parent / "started.log"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def leftovers(app: Path) -> list[str]:
    known = {app.name, "searchify-pdf.settings.json", "started.log"}
    return sorted(p.name for p in app.parent.iterdir() if p.name not in known)


def test_update_restarts_into_the_new_version(tmp_path: Path, site: Site) -> None:
    new = stand_in("1.1.0")
    app = install_old(tmp_path / "Apps folder", site, Release("1.1.0", new))
    result = update(app)
    assert (result.stdout.strip(), result.returncode) == ("installed", 0), result.stderr
    assert app.read_bytes() == new and app.stat().st_mode & 0o777 == 0o755
    [[version, arguments, pid, parent, reset]] = starts(app)
    assert (version, arguments, reset) == ("1.1.0", ["--after-update"], "1")
    assert pid != parent
    assert leftovers(app) == []
    assert (app.parent / "searchify-pdf.settings.json").read_text() == '{"mine": 1}'
    assert run(app).returncode == 0 and starts(app)[-1][0] == "1.1.0"


def test_new_version_that_fails_is_rolled_back(tmp_path: Path, site: Site) -> None:
    app = install_old(tmp_path / "app", site, Release("1.1.0", stand_in("1.1.0", "broken")))
    old = app.read_bytes()
    result = update(app)
    assert (result.stdout.strip(), result.returncode) == ("rolled_back", 1), result.stderr
    assert app.read_bytes() == old and leftovers(app) == []
    run(app)
    assert [entry[0] for entry in starts(app)] == ["1.1.0", "1.0.0"]


def test_file_the_system_cannot_execute_is_rolled_back(tmp_path: Path, site: Site) -> None:
    app = install_old(tmp_path / "app", site, Release("1.1.0", b"\x7fELF not really"))
    old = app.read_bytes()
    assert update(app).stdout.strip() == "rolled_back"
    assert app.read_bytes() == old and leftovers(app) == [] and starts(app) == []


@pytest.mark.parametrize(
    ("attack", "expected"),
    [
        ("file", "bad_checksum"),
        ("sums", "bad_signature"),
        ("key", "bad_signature"),
        ("cut", "download_failed"),
        ("old", "not_in_release"),
    ],
)
def test_attacks_never_run_or_replace_anything(
    tmp_path: Path, site: Site, attack: str, expected: str
) -> None:
    release = Release("1.1.0", stand_in("1.1.0"))
    if attack == "file":
        release.files[release.name] = stand_in("6.6.6")
    elif attack == "sums":
        release.files["SHA256SUMS"] = release.files["SHA256SUMS"].replace(b"LICENSE", b"license")
    elif attack == "key":
        release.sign(new_key()[0])
    elif attack == "cut":
        site.cut = release.name
    else:
        release.files["SHA256SUMS"] = release.files["SHA256SUMS"].replace(b"1.1.0", b"0.9.0")
        release.sign()
    app = install_old(tmp_path / "app", site, release)
    old = app.read_bytes()
    result = update(app)
    assert (result.stdout.strip(), result.returncode) == (expected, 1), result.stderr
    assert app.read_bytes() == old and leftovers(app) == [] and starts(app) == []


@pytest.mark.parametrize("crash_at", [0, 1, 2])
def test_power_loss_before_the_swap(tmp_path: Path, site: Site, crash_at: int) -> None:
    """0: before the journal, 1: before the previous version is kept, 2: before the swap."""
    app = install_old(tmp_path / "app", site, Release("1.1.0", stand_in("1.1.0")))
    assert update(app, crash_at).returncode == 9
    assert ".searchify-pdf.update-new" in leftovers(app)
    assert run(app).returncode == 0
    assert starts(app)[-1][0] == "1.0.0"
    assert leftovers(app) == []
    assert update(app).stdout.strip() == "installed"  # and a new attempt succeeds


def test_power_loss_after_the_swap(tmp_path: Path, site: Site) -> None:
    """The updating process is gone; whoever starts next confirms or goes back."""
    app = install_old(tmp_path / "app", site, Release("1.1.0", stand_in("1.1.0", "broken")))
    old, layout = app.read_bytes(), Layout(app)
    # The state on disk after the swap, with nobody left to watch the new version.
    os.link(app, layout.previous)
    layout.staged.write_bytes(stand_in("1.1.0", "broken"))
    layout.staged.chmod(0o755)
    layout.journal.write_text('{"from": "1.0.0", "to": "1.1.0"}')
    os.replace(layout.staged, app)
    assert run(app).returncode == 3  # the new version does not work …
    assert layout.previous.exists()
    assert run(layout.previous, "--hello").returncode == 0  # … the kept one repairs it
    assert app.read_bytes() == old and leftovers(app) == []
    assert starts(app)[-1][:2] == ["1.0.0", ["--hello"]]


def test_two_updates_at_once(tmp_path: Path, site: Site) -> None:
    app = install_old(tmp_path / "app", site, Release("1.1.0", stand_in("1.1.0")))
    results: list[str] = []
    threads = [
        threading.Thread(target=lambda: results.append(update(app).stdout.strip()))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert "installed" in results
    # "not_newer": the second one started late enough to be the new version already
    assert set(results) <= {"installed", "in_progress", "not_newer"}
    deadline = time.monotonic() + 10
    while leftovers(app) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert run(app).returncode == 0 and starts(app)[-1][0] == "1.1.0"
    assert leftovers(app) == []
