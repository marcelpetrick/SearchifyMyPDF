# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Reason codes of the self-update; the texts are in :mod:`searchify_pdf.i18n`."""

from __future__ import annotations

import enum


class UpdateProblem(enum.StrEnum):
    # why this installation cannot update itself (the release page is offered instead)
    NOT_CONFIGURED = "not_configured"  # no public key built in
    NOT_PACKAGED = "not_packaged"  # source, wheel or Docker installation
    UNSUPPORTED_PLATFORM = "unsupported_platform"  # no executable for this OS/architecture
    FOLDER_NOT_WRITABLE = "folder_not_writable"
    # why an update was stopped; the installed version is unchanged
    BUSY = "busy"  # a batch is running
    IN_PROGRESS = "in_progress"  # another instance is updating
    OTHER_INSTANCE = "other_instance"  # another window or command still runs
    CANCELLED = "cancelled"
    NOT_NEWER = "not_newer"
    DOWNLOAD_FAILED = "download_failed"
    BAD_SIGNATURE = "bad_signature"
    NOT_IN_RELEASE = "not_in_release"  # signed list has no such version and file name
    BAD_CHECKSUM = "bad_checksum"
    DISK_FULL = "disk_full"
    WRITE_FAILED = "write_failed"
    ROLLED_BACK = "rolled_back"  # the new version did not start; previous one restored
    # the swap happened, but the outcome is not certain
    UNCONFIRMED = "unconfirmed"  # still starting after the time limit
    ROLLBACK_FAILED = "rollback_failed"


class UpdateError(Exception):
    """The update stopped for ``problem``; ``detail`` is technical, untranslated text."""

    def __init__(self, problem: UpdateProblem, detail: str = "") -> None:
        super().__init__(f"{problem.value}: {detail}" if detail else problem.value)
        self.problem = problem
        self.detail = detail
