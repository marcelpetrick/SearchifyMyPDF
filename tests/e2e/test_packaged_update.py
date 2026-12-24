# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Self-update between real packaged executables (#2, ADR 0019).

The new version is the executable under test, unchanged. The old version is a test build:
a temporary copy of the sources gets version 0.0.1, the public half of a throwaway key and
an entry script that clicks for the window test, and is built by that copy's own
``build_linux_binary.sh``. The shipped application has no option or variable for any of
this. A container without network plays GitHub over TLS (see update_driver.py), so the
real addresses, certificate checks and redirects are used.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from searchify_pdf.updater import keys
from searchify_pdf.updater.swap import Layout, write_journal
from tests.updatekit import Release

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(3000)]
BINARY = os.environ.get("SEARCHIFY_E2E_BINARY", "")
BUILDER = "searchify-pdf-builder:local"
ROOT = Path(__file__).resolve().parents[2]
OLD_VERSION = "0.0.1"
HOSTS = ("github.com", "api.github.com", "release-assets.githubusercontent.com")
SETTINGS = "searchify-pdf.settings.json"

if not BINARY or not Path(BINARY).is_file() or shutil.which("docker") is None:
    pytest.skip("packaged binary or docker not available", allow_module_level=True)

TEST_ENTRY = """
import multiprocessing, os, sys
from searchify_pdf.__main__ import main

def click_for_the_test():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    from searchify_pdf.ui import app
    create = app.create_window
    def create_window(*args, **kwargs):
        application, window = create(*args, **kwargs)
        def answer(icon, title, text, buttons):
            print("TEST-BUILD asked:", text, flush=True)
            if len(asked) == 1:
                print("TEST-BUILD stopped", flush=True)
            asked.append(text)
            return QMessageBox.StandardButton.No if len(asked) > 1 else QMessageBox.StandardButton.Yes
        asked = []
        window.message = answer
        QTimer.singleShot(200, window.update_button.click)
        return application, window
    app.create_window = create_window

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if os.environ.pop("SEARCHIFY_TEST_BUILD_CLICKS", ""):
        click_for_the_test()
    sys.exit(main())
"""


def prepare_test_tree(tree: Path, public_key: str) -> None:
    """A copy of what the build reads, with the test version, key and entry script."""
    for folder in ("src", "packaging", "scripts"):
        shutil.copytree(ROOT / folder, tree / folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "uv.lock", "README.md", "LICENSE"):
        shutil.copy2(ROOT / name, tree / name)
    if (ROOT / ".cache" / "tessdata").is_dir():
        shutil.copytree(ROOT / ".cache" / "tessdata", tree / ".cache" / "tessdata")
    package = tree / "src" / "searchify_pdf"
    for path, pattern, value in (
        (package / "_version.py", r'^__version__ = ".*"$', f'__version__ = "{OLD_VERSION}"'),
        (
            package / "updater" / "keys.py",
            r"^TRUSTED_KEYS: tuple\[str, \.\.\.\] = .*$",
            f'TRUSTED_KEYS: tuple[str, ...] = ("{public_key}",)',
        ),
    ):
        text, count = re.subn(pattern, value, path.read_text(), flags=re.MULTILINE)
        assert count == 1, path
        path.write_text(text)
    (tree / "packaging" / "linux" / "entry.py").write_text(TEST_ENTRY)


def write_certificates(work: Path, names: tuple[str, ...] = HOSTS) -> None:
    now = datetime.datetime.now(datetime.UTC)
    day = datetime.timedelta(days=1)
    authority, server = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(
        ec.SECP256R1()
    )
    issuer = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Throwaway test CA")])
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, names[0])])

    def build(name: x509.Name, key: Any, ca: bool) -> x509.CertificateBuilder:
        return (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - day)
            .not_valid_after(now + day)
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        )

    root = build(issuer, authority, True).sign(authority, hashes.SHA256())
    alternative = x509.SubjectAlternativeName([x509.DNSName(name) for name in names])
    leaf = build(subject, server, False).add_extension(alternative, critical=False)
    (work / "authority.crt").write_bytes(root.public_bytes(Encoding.PEM))
    (work / "server.crt").write_bytes(
        leaf.sign(authority, hashes.SHA256()).public_bytes(Encoding.PEM)
    )
    (work / "server.private").write_bytes(
        server.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    )


def write_release(work: Path, release: Release, assets: str) -> None:
    (work / "release").mkdir(parents=True)
    for name, content in release.files.items():
        (work / "release" / name).write_bytes(content)
    page = f"https://github.com/marcelpetrick/SearchifyMyPDF/releases/tag/v{release.version}"
    latest = {"tag_name": f"v{release.version}", "html_url": page}
    (work / "latest.json").write_text(json.dumps(latest))
    (work / "hosts.json").write_text(json.dumps({"assets": assets}))
    shutil.copy2(Path(__file__).with_name("update_driver.py"), work / "driver.py")


@dataclasses.dataclass
class Kit:
    release: Release  # holds the throwaway private key, in memory only
    old: Path
    new: bytes


@pytest.fixture(scope="module")
def kit(tmp_path_factory: pytest.TempPathFactory) -> Kit:
    new = Path(BINARY)
    match = re.fullmatch(r"searchify-pdf-(\d+\.\d+\.\d+)-linux-x86_64", new.name)
    assert match is not None, new.name
    content = new.read_bytes()
    release = Release(match[1], content)
    folder = tmp_path_factory.mktemp("test-build")
    tree, out = folder / "tree", folder / "out"
    tree.mkdir()
    prepare_test_tree(tree, release.public)
    build = subprocess.run(
        [str(tree / "scripts" / "build_linux_binary.sh"), str(out)],
        capture_output=True,
        text=True,
        timeout=2400,
        check=False,
    )
    assert build.returncode == 0, (build.stdout + build.stderr)[-3000:]
    return Kit(release, out / f"searchify-pdf-{OLD_VERSION}-linux-x86_64", content)


class Desk:
    """One user's folder with the old version, and the release offered to it."""

    def __init__(self, tmp_path: Path, kit: Kit, executable: bytes | None = None) -> None:
        self.work, folder = tmp_path / "work", tmp_path / "Apps folder"
        folder.mkdir()
        self.app = folder / "searchify-pdf"
        shutil.copy2(kit.old, self.app)
        (folder / SETTINGS).write_text('{"schema_version": 1}')
        release = kit.release
        if executable is not None:
            release = Release(kit.release.version, executable)
            release.sign(kit.release.private)
        write_release(self.work, release, f"https://{HOSTS[2]}")
        write_certificates(self.work)
        (self.work / "hosts").write_text(f"127.0.0.1 localhost {' '.join(HOSTS)}\n")

    def run(self, mode: str, start: str = "searchify-pdf") -> dict[str, Any]:
        """``start`` is the file asked for its version at the end."""
        # uv installs a versioned folder and a link to it: take the first match only.
        python = (
            "for python in /opt/python/cpython-3.12*/bin/python3.12; do "
            'exec "$python" /work/driver.py "$@"; done'
        )
        done = subprocess.run(
            [
                *("docker", "run", "--rm", "--init", "--network", "none"),
                *("--sysctl", "net.ipv4.ip_unprivileged_port_start=0"),  # HTTPS on 443
                *("--user", f"{os.getuid()}:{os.getgid()}"),
                *("-v", f"{self.app.parent}:/app", "-v", f"{self.work}:/work"),
                *("-v", f"{self.work / 'hosts'}:/etc/hosts:ro", "-e", "HOME=/tmp"),
                *(BUILDER, "bash", "-c", python, "driver"),
                *("/work", "/app/searchify-pdf", mode, "443", start),
            ],
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        result: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
        return result


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def assert_clean(desk: Desk, result: dict[str, Any], content: bytes, version: str) -> None:
    """The installed file is ``content``, works, and nothing of the update is left."""
    assert digest(desk.app.read_bytes()) == digest(content), result
    assert desk.app.stat().st_mode & 0o111
    assert result["version"] == f"searchify-pdf {version}", result
    assert result["files_after"] == ["searchify-pdf", SETTINGS], result
    assert (desk.app.parent / SETTINGS).read_text() == '{"schema_version": 1}'


def broken(kit: Kit) -> bytes:
    """A correctly signed executable that starts, but cannot unpack itself."""
    return kit.new[: len(kit.new) // 2]


def test_command_line_update(tmp_path: Path, kit: Kit) -> None:
    desk = Desk(tmp_path, kit)
    result = desk.run("cli")
    assert result["code"] == 0, result
    assert f"Searchify PDF {kit.release.version} is installed" in result["output"]
    assert_clean(desk, result, kit.new, kit.release.version)
    redirected = [path for path in result["requests"] if path.count("/") == 1]
    assert redirected == ["/SHA256SUMS", "/SHA256SUMS.sig", f"/{kit.release.name}"]


def test_window_update_restarts_into_the_new_version(tmp_path: Path, kit: Kit) -> None:
    desk = Desk(tmp_path, kit)
    result = desk.run("gui")
    assert result["code"] == 0, result  # the old window has closed itself …
    assert result["running"], result  # … and the new one is open
    assert result["output"].count("TEST-BUILD asked") == 1, result
    assert_clean(desk, result, kit.new, kit.release.version)


@pytest.mark.parametrize("mode", ["cli", "gui"])
def test_new_version_that_cannot_start_is_rolled_back(tmp_path: Path, kit: Kit, mode: str) -> None:
    desk = Desk(tmp_path, kit, broken(kit))
    result = desk.run(mode)
    assert "The previous version was restored" in result["output"], result
    assert result["code"] == (1 if mode == "cli" else None), result  # the window stays open
    assert_clean(desk, result, kit.old.read_bytes(), OLD_VERSION)


def test_kept_version_repairs_an_interrupted_update(tmp_path: Path, kit: Kit) -> None:
    """Power was lost right after the swap, and the new version cannot start."""
    desk = Desk(tmp_path, kit)
    layout = Layout(desk.app)
    desk.app.rename(layout.previous)
    desk.app.write_bytes(broken(kit))
    desk.app.chmod(0o755)
    write_journal(layout, OLD_VERSION, kit.release.version)
    result = desk.run("plain", layout.previous.name)
    assert result["version_code"] == 0, result
    assert_clean(desk, result, kit.old.read_bytes(), OLD_VERSION)


@pytest.mark.skipif(bool(keys.TRUSTED_KEYS), reason="this version can update itself")
def test_shipped_executable_without_a_key_only_names_the_page(tmp_path: Path, kit: Kit) -> None:
    desk = Desk(tmp_path, kit)
    desk.app.write_bytes(kit.new)
    latest = json.loads((desk.work / "latest.json").read_text())
    latest["tag_name"] = "v99.0.0"
    (desk.work / "latest.json").write_text(json.dumps(latest))
    result = desk.run("cli")
    assert result["code"] == 1 and "cannot install updates itself" in result["output"], result
    assert len(result["requests"]) == 1  # only the check
    assert_clean(desk, result, kit.new, kit.release.version)
