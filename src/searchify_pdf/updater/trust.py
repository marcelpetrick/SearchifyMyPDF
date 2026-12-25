# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""What makes a downloaded executable trustworthy (ADR 0019). Pure functions, no I/O.

``SHA256SUMS`` is signed with Ed25519. Its lines bind a hash to a file name, and the file
name contains version, OS and architecture. So only the exact name expected for the
offered version is accepted, and a genuine list from another release never matches it.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Sequence

from searchify_pdf.updater.problems import UpdateError, UpdateProblem

SIGNATURE_BYTES = 64
_LINE = re.compile(r"([0-9a-f]{64}) [ *]([A-Za-z0-9][A-Za-z0-9._+-]*)")
_PLATFORMS = {
    ("Linux", "x86_64"): "linux-x86_64",
    ("Windows", "amd64"): "windows-x86_64.exe",
    ("Darwin", "arm64"): "macos-arm64",
    ("Darwin", "x86_64"): "macos-x86_64",  # optional build: may be NOT_IN_RELEASE
}


def asset_name(version: str, system: str, machine: str) -> str | None:
    """Release file for this OS and architecture, or None when there is none."""
    platform = _PLATFORMS.get((system, machine.lower()))
    return None if platform is None else f"searchify-pdf-{version}-{platform}"


def decode_keys(keys: Sequence[str]) -> list[bytes]:
    """Raw public keys; an entry that is not a 32-byte base64 value is ignored."""
    decoded = []
    for key in keys:
        try:
            raw = base64.b64decode(key, validate=True)
        except (binascii.Error, ValueError):
            continue
        if len(raw) == 32:
            decoded.append(raw)
    return decoded


def verify_signature(data: bytes, signature: bytes, keys: Sequence[str]) -> None:
    """Raise unless one of ``keys`` made ``signature`` over exactly ``data``."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if len(signature) == SIGNATURE_BYTES:
        for raw in decode_keys(keys):
            try:
                Ed25519PublicKey.from_public_bytes(raw).verify(signature, data)
            except InvalidSignature:
                continue
            return
    raise UpdateError(UpdateProblem.BAD_SIGNATURE)


def signed_digest(sums: bytes, name: str) -> str:
    """SHA-256 of ``name`` in the (already verified) ``sums``; strict about the format."""
    digests: dict[str, str] = {}
    try:
        lines = sums.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise UpdateError(UpdateProblem.NOT_IN_RELEASE, "malformed SHA256SUMS") from exc
    for line in lines:
        match = _LINE.fullmatch(line)
        if match is None or match[2] in digests:
            raise UpdateError(UpdateProblem.NOT_IN_RELEASE, "malformed SHA256SUMS")
        digests[match[2]] = match[1]
    if name not in digests:
        raise UpdateError(UpdateProblem.NOT_IN_RELEASE, name)
    return digests[name]
