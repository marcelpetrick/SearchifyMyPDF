# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The self-update as one object for GUI and command line (ADR 0019).

Order: refuse early (:meth:`SelfUpdater.problem`) → :meth:`SelfUpdater.stage` downloads
and verifies → :meth:`SelfUpdater.install` swaps, starts the new version and waits until
it reports a successful start. If the new version exits before that, the previous one is
put back. No process is ever killed here.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NoReturn, Protocol

import psutil

from searchify_pdf import __version__
from searchify_pdf.platform.runtime import external_env
from searchify_pdf.platform.updates import parse_version
from searchify_pdf.storage.locks import FileLock
from searchify_pdf.updater import download, keys, swap, trust
from searchify_pdf.updater.problems import UpdateError, UpdateProblem

CHECKSUMS = "SHA256SUMS"
SIGNATURE = "SHA256SUMS.sig"
CONFIRM_FLAG = "--confirm-update"
START_SECONDS = 120.0
POLL_SECONDS = 0.1


class StartedProcess(Protocol):
    def poll(self) -> int | None: ...


@dataclasses.dataclass(frozen=True, slots=True)
class Installation:
    """What is running: which file, which version, on which platform."""

    executable: Path
    version: str
    frozen: bool
    system: str
    machine: str
    bundle: Path | None = None  # PyInstaller's unpacked files
    appimage: bool = False


def current_installation() -> Installation:
    bundle = getattr(sys, "_MEIPASS", None)
    return Installation(
        executable=Path(sys.executable).resolve(),
        version=__version__,
        frozen=bool(getattr(sys, "frozen", False)),
        system=platform.system(),
        machine=platform.machine(),
        bundle=Path(bundle) if bundle else None,
        appimage=bool(os.environ.get("APPIMAGE")),
    )


def fresh_environment(env: Mapping[str, str], bundle: Path | None) -> dict[str, str]:
    """Environment for a new, independent instance of a one-file executable.

    ``PYINSTALLER_RESET_ENVIRONMENT`` makes it unpack its own files instead of using
    ours, which disappear when this process ends. Our additions to the library and
    program search paths are taken back.
    """
    result = external_env(dict(env))
    if bundle is not None:
        own = str(bundle / "bin")
        parts = [part for part in result.get("PATH", "").split(os.pathsep) if part != own]
        result["PATH"] = os.pathsep.join(parts)
        if result.get("TESSDATA_PREFIX") == str(bundle / "tessdata"):
            del result["TESSDATA_PREFIX"]
    result["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return result


def start_process(command: Sequence[str], env: Mapping[str, str]) -> subprocess.Popen[bytes]:
    """Start the new version so that it outlives this process and its terminal."""
    return subprocess.Popen(
        list(command),
        env=dict(env),
        stdin=subprocess.DEVNULL,
        start_new_session=(os.name == "posix"),
    )


def _ancestors(process: psutil.Process) -> set[int]:
    """Process ids above ``process``, as far as the system lets us look."""
    found = set()
    with contextlib.suppress(psutil.Error):  # e.g. ``hidepid`` hides other users' processes
        while (parent := process.parent()) is not None:
            found.add(parent.pid)
            process = parent
    return found


def other_instances(executable: Path) -> list[int]:
    """Other running copies of ``executable``, without our own parents and children.

    They would start their OCR workers from the replaced file. Processes of other users
    may be invisible; that is a documented limit.
    """
    me = psutil.Process()
    above = {me.pid, *_ancestors(me)}
    found = []
    for process in psutil.process_iter(["pid", "exe"]):
        exe = process.info["exe"]
        if not exe or process.pid in above or Path(exe) != executable:
            continue
        if me.pid not in _ancestors(process):
            found.append(process.pid)
    return found


def folder_writable(folder: Path) -> bool:
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def file_digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class SelfUpdater:
    def __init__(
        self,
        installation: Installation | None = None,
        *,
        trusted_keys: Sequence[str] | None = None,
        opener: download.Opener = download.open_url,
        starter: Callable[[Sequence[str], Mapping[str, str]], StartedProcess] = start_process,
        others: Callable[[Path], list[int]] = other_instances,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        start_seconds: float = START_SECONDS,
    ) -> None:
        self.installation = installation or current_installation()
        self._keys = keys.TRUSTED_KEYS if trusted_keys is None else tuple(trusted_keys)
        self._opener = opener
        self._starter = starter
        self._others = others
        self._clock = clock
        self._sleep = sleep
        self._start_seconds = start_seconds
        self.layout = swap.Layout(self.installation.executable)
        self._lock = FileLock(self.layout.lock)
        self._staged_version = ""

    # ------------------------------------------------------------------ availability
    def problem(self) -> UpdateProblem | None:
        """Why this installation cannot update itself; None when it can."""
        here = self.installation
        if not trust.decode_keys(self._keys):
            return UpdateProblem.NOT_CONFIGURED
        if not here.frozen or here.appimage:
            return UpdateProblem.NOT_PACKAGED
        if self._strategy() is None or self._asset(here.version) is None:
            return UpdateProblem.UNSUPPORTED_PLATFORM
        if not folder_writable(here.executable.parent):
            return UpdateProblem.FOLDER_NOT_WRITABLE
        return None

    def _strategy(self) -> swap.SwapStrategy | None:
        return swap.strategy_for(self.installation.system, self.installation.executable)

    def _asset(self, version: str) -> str | None:
        return trust.asset_name(version, self.installation.system, self.installation.machine)

    # ------------------------------------------------------------------ download + verify
    def stage(
        self,
        version: str,
        *,
        progress: download.Progress = lambda done, total: None,
        cancel: threading.Event | None = None,
    ) -> None:
        """Download and verify ``version`` beside the installed file; nothing is swapped.

        On success the update lock stays held until :meth:`install` or :meth:`discard`.
        """
        cancel = cancel or threading.Event()
        problem = self.problem()
        if problem is not None:
            raise UpdateError(problem)
        name = self._asset(version)
        assert name is not None  # noqa: S101 - problem() covers the platform
        offered, installed = parse_version(version), parse_version(self.installation.version)
        if offered is None or installed is None or offered <= installed:
            raise UpdateError(UpdateProblem.NOT_NEWER, version)
        self._acquire()
        try:
            if self.layout.journal.exists():
                # An earlier swap is unconfirmed: the installed file is not the running
                # version any more, and another swap would replace the only good copy.
                raise UpdateError(UpdateProblem.UNCONFIRMED, str(self.layout.previous))
            sums = self._metadata(version, CHECKSUMS, cancel)
            signature = self._metadata(version, SIGNATURE, cancel)
            trust.verify_signature(sums, signature, self._keys)
            expected = trust.signed_digest(sums, name)
            self.layout.staged.unlink(missing_ok=True)
            download.fetch_executable(
                download.asset_url(version, name),
                self.layout.staged,
                free_bytes=lambda: shutil.disk_usage(self.layout.target.parent).free,
                progress=progress,
                cancel=cancel,
                opener=self._opener,
                clock=self._clock,
            )
            if file_digest(self.layout.staged) != expected:  # what is really on the disk
                raise UpdateError(UpdateProblem.BAD_CHECKSUM, name)
        except OSError as exc:
            self.discard()
            raise download.write_problem(exc) from exc
        except BaseException:
            self.discard()
            raise
        self._staged_version = version

    def _acquire(self) -> None:
        try:
            acquired = self._lock.acquire()
        except OSError as exc:
            raise download.write_problem(exc) from exc
        if not acquired:
            raise UpdateError(UpdateProblem.IN_PROGRESS)

    def _metadata(self, version: str, name: str, cancel: threading.Event) -> bytes:
        return download.fetch_metadata(
            download.asset_url(version, name),
            cancel=cancel,
            opener=self._opener,
            clock=self._clock,
        )

    def discard(self) -> None:
        """Drop a staged download and let other instances update again."""
        self._staged_version = ""
        if self._lock.held:
            swap.remove(self.layout.staged)
            self._lock.release()

    # ------------------------------------------------------------------ swap + restart
    def install(self, arguments: Sequence[str] = ()) -> None:
        """Swap the staged version in, start it with ``arguments`` and wait for its report.

        Returns when the new version confirmed its start; the caller should then exit.
        Raises :class:`UpdateError` otherwise; except for ``UNCONFIRMED`` and
        ``ROLLBACK_FAILED`` the installed version is then the one from before.
        """
        strategy, version = self._strategy(), self._staged_version
        if strategy is None or not version:
            raise RuntimeError("install() needs a successful stage()")
        try:
            if self._others(self.layout.target):
                raise UpdateError(UpdateProblem.OTHER_INSTANCE)
            try:
                swap.adopt_mode(self.layout)
                swap.write_journal(self.layout, self.installation.version, version)
                strategy.swap(self.layout)
            except OSError as exc:
                if self.layout.target.exists():  # else keep the only copy restorable
                    swap.remove(self.layout.journal)
                    swap.remove(self.layout.previous)
                raise download.write_problem(exc) from exc
            self._start_and_watch(strategy, arguments)
        finally:
            self.discard()

    def _start_and_watch(self, strategy: swap.SwapStrategy, arguments: Sequence[str]) -> None:
        command = [str(self.layout.target), *arguments]
        env = fresh_environment(os.environ, self.installation.bundle)
        try:
            process = self._starter(command, env)
        except OSError as exc:
            self._roll_back(strategy, str(exc))
        deadline = self._clock() + self._start_seconds
        while self.layout.journal.exists():
            code = process.poll()
            if code is not None:
                if not self.layout.journal.exists():
                    return  # confirmed just before it ended
                self._roll_back(strategy, f"exit code {code}")
            if self._clock() > deadline:
                raise UpdateError(UpdateProblem.UNCONFIRMED, str(self.layout.previous))
            self._sleep(POLL_SECONDS)

    def _roll_back(self, strategy: swap.SwapStrategy, detail: str) -> NoReturn:
        try:
            strategy.restore(self.layout)
        except OSError as exc:
            raise UpdateError(
                UpdateProblem.ROLLBACK_FAILED, f"{self.layout.previous}: {exc}"
            ) from exc
        swap.remove(self.layout.journal)
        raise UpdateError(UpdateProblem.ROLLED_BACK, detail)


# ---------------------------------------------------------------------- start-up hooks
def confirm_current_start(installation: Installation | None = None) -> None:
    """Tell a waiting updater that this version works, and clean up after an update."""
    here = installation or current_installation()
    if here.frozen:
        with contextlib.suppress(OSError):  # e.g. a read-only folder: nothing to do there
            swap.confirm_started(swap.Layout(here.executable), here.version)


def continue_as_restored(
    arguments: Sequence[str], installation: Installation | None = None
) -> int | None:
    """Started as the kept previous version: restore it and run it under its real name.

    Returns that run's exit code, or None when this is an ordinary start.
    """
    here = installation or current_installation()
    if not here.frozen:
        return None
    restored = None
    with contextlib.suppress(OSError):
        restored = swap.restore_if_previous(here.executable)
    if restored is None:
        return None
    env = fresh_environment(os.environ, here.bundle)
    return subprocess.run([str(restored), *arguments], env=env, check=False).returncode
