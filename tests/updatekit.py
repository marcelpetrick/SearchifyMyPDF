# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""A signed stand-in release for the self-update tests. Keys exist only in memory."""

from __future__ import annotations

import base64
import hashlib
import io
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from searchify_pdf.updater.service import CHECKSUMS, SIGNATURE, Installation


class Response(io.BytesIO):
    """An HTTP answer; ``length`` overrides the announced Content-Length."""

    def __init__(self, body: bytes, length: str | None = None) -> None:
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body)) if length is None else length}


def new_key() -> tuple[Ed25519PrivateKey, str]:
    private = Ed25519PrivateKey.generate()
    return private, base64.b64encode(private.public_key().public_bytes_raw()).decode()


class Release:
    """Files of one release by name; usable as the updater's ``opener``."""

    def __init__(self, version: str, executable: bytes, *, name: str = "") -> None:
        self.version = version
        self.private, self.public = new_key()
        self.name = name or f"searchify-pdf-{version}-linux-x86_64"
        digest = hashlib.sha256(executable).hexdigest()
        other = hashlib.sha256(b"license").hexdigest()
        self.files = {
            self.name: executable,
            CHECKSUMS: f"{other}  LICENSE.txt\n{digest}  {self.name}\n".encode(),
        }
        self.requested: list[str] = []
        self.sign()

    def sign(self, private: Ed25519PrivateKey | None = None) -> None:
        self.files[SIGNATURE] = (private or self.private).sign(self.files[CHECKSUMS])

    def __call__(self, url: str) -> Any:
        self.requested.append(url)
        name = url.rsplit("/", 1)[1]
        if name not in self.files:
            raise urllib.error.HTTPError(url, 404, "Not Found", Message(), None)
        return Response(self.files[name])


def installation(executable: Path, version: str = "1.0.0", **changes: Any) -> Installation:
    values: dict[str, Any] = {
        "executable": executable,
        "version": version,
        "frozen": True,
        "system": "Linux",
        "machine": "x86_64",
    }
    return Installation(**{**values, **changes})
