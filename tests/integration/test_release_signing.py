# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""scripts/sign_release.sh makes what the self-update accepts (#2, ADR 0019).

Throwaway keys only. The release itself is signed by OpenSSL and checked by the app's own
verification code.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from searchify_pdf.updater.trust import verify_signature
from tests.updatekit import new_key

pytestmark = pytest.mark.skipif(
    os.name == "nt" or shutil.which("openssl") is None, reason="needs bash and OpenSSL"
)
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
SUMS = f"{'a' * 64}  searchify-pdf-1.2.3-linux-x86_64\n".encode()


@pytest.fixture
def release(tmp_path: Path) -> Path:
    folder = tmp_path / "release"
    folder.mkdir()
    (folder / "SHA256SUMS").write_bytes(SUMS)
    return folder


def pem(key: Ed25519PrivateKey) -> str:
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()


def sign(release: Path, tag: str, key: str, trusted: str = "") -> subprocess.CompletedProcess[str]:
    keys = release.parent / "keys.py"
    keys.write_text(trusted)
    return subprocess.run(
        [str(SCRIPTS / "sign_release.sh"), str(release), tag, str(keys)],
        env={**os.environ, "UPDATE_SIGNING_KEY": key},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_signature_is_accepted_by_the_app(release: Path) -> None:
    other_public = new_key()[1]
    private, public = new_key()
    trusted = f'KEYS = (\n    "{other_public}",\n    "{public}",\n)\n'
    result = sign(release, "v1.2.3", pem(private), trusted)
    assert result.returncode == 0, result.stderr
    verify_signature(SUMS, (release / "SHA256SUMS.sig").read_bytes(), [public])
    assert "PRIVATE" not in result.stdout + result.stderr


@pytest.mark.parametrize("tag", ["", "v1.2.3-alpha.1", "v1.2", "main"])
def test_only_final_versions_are_signed(release: Path, tag: str) -> None:
    private, public = new_key()
    result = sign(release, tag, pem(private), f'"{public}"\n')
    assert result.returncode == 0 and "not signed" in result.stdout
    assert not (release / "SHA256SUMS.sig").exists()


def test_without_a_secret_nothing_changes(release: Path) -> None:
    result = sign(release, "v1.2.3", "")
    assert result.returncode == 0 and "without SHA256SUMS.sig" in result.stdout
    assert [p.name for p in release.iterdir()] == ["SHA256SUMS"]


def test_key_that_the_app_does_not_trust_stops_the_release(release: Path) -> None:
    private, public = new_key()
    for trusted in ("", f'# "{public}"\n', f'"{new_key()[1]}"\n'):
        result = sign(release, "v1.2.3", pem(private), trusted)
        assert result.returncode == 1 and "not made by any" in result.stderr
        assert not (release / "SHA256SUMS.sig").exists()


def test_release_of_another_version_or_a_bad_key_stops(release: Path) -> None:
    private, public = new_key()
    wrong = sign(release, "v9.9.9", pem(private), f'"{public}"\n')
    assert wrong.returncode == 1 and "no executable of v9.9.9" in wrong.stderr
    assert sign(release, "v1.2.3", "not a key", f'"{public}"\n').returncode != 0
    assert not (release / "SHA256SUMS.sig").exists()
