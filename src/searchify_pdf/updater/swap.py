# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Put a verified executable in place of the installed one, and back (ADR 0019).

All files live beside the executable ``NAME``, on the same file system, so every step is
one atomic rename:

* ``.NAME.update-new``    the download, not executable until it is verified
* ``.NAME.update.json``   the journal: written before the swap, removed by the *new*
  version once it has started, so its absence means "confirmed"
* ``NAME.before-update``  the previous version (``NAME.before-update.exe`` on Windows),
  kept until that confirmation. Starting it by hand puts it back.
* ``.NAME.update.lock``   held by the updating process

Settings files are never touched. The installed file keeps its name, because launchers
and shortcuts point at it.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import glob
import json
import os
import shutil
import stat
from pathlib import Path
from typing import Protocol

from searchify_pdf.storage.atomic import atomic_write_bytes
from searchify_pdf.storage.locks import FileLock

PREVIOUS = ".before-update"  # distinctive: such a file is deleted once obsolete
NO_HARDLINK_ERRNOS = {
    errno.EPERM,
    errno.ENOTSUP,  # macOS, where it differs from EOPNOTSUPP
    errno.EOPNOTSUPP,
    errno.ENOSYS,
    errno.EMLINK,
    errno.EINVAL,
}


@dataclasses.dataclass(frozen=True, slots=True)
class Layout:
    """The installed executable and the update files beside it."""

    target: Path

    @property
    def staged(self) -> Path:
        return self.target.with_name(f".{self.target.name}.update-new")

    @property
    def journal(self) -> Path:
        return self.target.with_name(f".{self.target.name}.update.json")

    @property
    def lock(self) -> Path:
        return self.target.with_name(f".{self.target.name}.update.lock")

    @property
    def previous(self) -> Path:
        name = self.target.name
        if name.lower().endswith(".exe"):
            return self.target.with_name(f"{name[:-4]}{PREVIOUS}{name[-4:]}")
        return self.target.with_name(f"{name}{PREVIOUS}")

    @classmethod
    def of_previous(cls, path: Path) -> Layout | None:
        """The layout whose previous version is ``path``, or None for any other file."""
        name, exe = path.name, ""
        if name.lower().endswith(".exe"):
            name, exe = name[:-4], name[-4:]
        if not name.endswith(PREVIOUS) or name == PREVIOUS:
            return None
        return cls(path.with_name(f"{name.removesuffix(PREVIOUS)}{exe}"))


def remove(path: Path) -> None:
    """Best effort: on Windows a file that still runs is removed on a later start."""
    with contextlib.suppress(OSError):
        path.unlink()


def sync_folder(folder: Path) -> None:
    """Make renames durable where the platform lets a folder be flushed."""
    with contextlib.suppress(OSError):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class SwapStrategy(Protocol):
    """The platform step. An app bundle or installer adds its own implementation."""

    def swap(self, layout: Layout) -> None:
        """Install ``layout.staged`` as ``layout.target``, keeping ``layout.previous``.

        On an :class:`OSError` the installed version is still, or again, in place.
        """

    def restore(self, layout: Layout) -> None:
        """Install ``layout.previous`` as ``layout.target`` again."""


class PosixSwap:
    """Linux and macOS: the target name always refers to a complete executable."""

    def swap(self, layout: Layout) -> None:
        layout.previous.unlink(missing_ok=True)
        try:
            os.link(layout.target, layout.previous)
        except OSError as exc:
            if exc.errno not in NO_HARDLINK_ERRNOS:
                raise
            try:
                shutil.copy2(layout.target, layout.previous)  # e.g. exFAT
            except OSError:
                remove(layout.previous)
                raise
        os.replace(layout.staged, layout.target)
        sync_folder(layout.target.parent)

    def restore(self, layout: Layout) -> None:
        os.replace(layout.previous, layout.target)
        sync_folder(layout.target.parent)


class WindowsSwap:
    """Windows: a running executable can be renamed, but neither replaced nor deleted."""

    def swap(self, layout: Layout) -> None:
        os.replace(layout.target, layout.previous)
        try:
            os.replace(layout.staged, layout.target)
        except OSError:
            os.replace(layout.previous, layout.target)
            raise

    def restore(self, layout: Layout) -> None:
        os.replace(layout.previous, layout.target)


def strategy_for(system: str, target: Path) -> SwapStrategy | None:
    """The platform step for ``target``, or None when it cannot be updated in place."""
    if any(parent.suffix == ".app" for parent in target.parents):
        return None  # a signed bundle must be replaced as a whole
    if system == "Windows":
        return WindowsSwap()
    if system in {"Linux", "Darwin"}:
        return PosixSwap()
    return None


def adopt_mode(layout: Layout) -> None:
    """Give the verified download the permissions of the installed file, executable."""
    mode = stat.S_IMODE(layout.target.stat().st_mode) & 0o777
    layout.staged.chmod(mode | stat.S_IXUSR)


def write_journal(layout: Layout, old: str, new: str) -> None:
    atomic_write_bytes(layout.journal, json.dumps({"from": old, "to": new}).encode())


def journal_target_version(layout: Layout) -> str | None:
    """The version being installed; None without a readable journal."""
    try:
        data = json.loads(layout.journal.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = data.get("to") if isinstance(data, dict) else None
    return version if isinstance(version, str) else None


def confirm_started(layout: Layout, version: str) -> None:
    """Called by every packaged start that got as far as working normally.

    The new version confirms itself by removing the journal, which the updating process
    waits for. Any other start clears what an interrupted or finished update left, unless
    a running update holds the lock.
    """
    leftovers = (layout.journal, layout.staged, layout.previous)
    if not any(path.exists() for path in leftovers):
        return
    if journal_target_version(layout) == version:
        remove(layout.journal)
        if not layout.journal.exists():  # otherwise a rollback must stay possible
            remove(layout.previous)
        return
    with FileLock(layout.lock) as lock:
        if lock.acquire():
            unfinished = f".{glob.escape(layout.journal.name)}.*.tmp"
            for path in (*leftovers, *layout.target.parent.glob(unfinished)):
                remove(path)


def restore_if_previous(executable: Path) -> Path | None:
    """When the kept previous version was started by hand: put it back in place.

    Returns the executable to continue with, or None when there is nothing to restore.
    This is the way back after a power loss between the two Windows renames, or when the
    new version cannot start at all.
    """
    layout = Layout.of_previous(executable)
    if layout is None or not layout.journal.exists():
        return None
    with FileLock(layout.lock) as lock:
        if not lock.acquire():
            return None  # the update is still being watched and may yet succeed
        try:
            os.replace(executable, layout.target)
        except OSError:
            return None  # e.g. the new version is running on Windows
        remove(layout.journal)
        remove(layout.staged)
    return layout.target
