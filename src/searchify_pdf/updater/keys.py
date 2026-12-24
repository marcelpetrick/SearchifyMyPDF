# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Public keys whose signatures on ``SHA256SUMS`` this build accepts (ADR 0019).

Each entry is the base64 form of a raw 32-byte Ed25519 public key. While the tuple is
empty, self-update is unavailable and the app only offers the release page. There is
deliberately no setting, option or environment variable that adds a key.

``docs/release-signing.md`` describes how the project owner creates, rotates and revokes
the key. Never put a private key into the repository.
"""

from __future__ import annotations

TRUSTED_KEYS: tuple[str, ...] = ()
