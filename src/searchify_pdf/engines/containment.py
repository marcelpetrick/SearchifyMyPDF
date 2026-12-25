# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Runs the OCR worker and the PDF service in a Windows AppContainer (#13, ADR 0016).

An AppContainer must be chosen when a process is created, so unlike the other sandbox
layers this one is applied by the application, not by the worker itself. The container
has no capabilities: no network, and no access to any file that doesn't name it.

**What gets a grant.** Only folders nobody else uses: the one a one-file build unpacked
itself into for this run, a data folder of this run, and the private work folder of each
child. User documents never do; the worker gets open handles instead.
From source, the runtime is a Python installation that other programs may share, so the
container is used only when ``SEARCHIFY_PDF_SANDBOX=appcontainer`` (or ``lpac``) asks.

**A grant locks Low integrity out.** While the permissions of a file name an app container,
a process at Low integrity can't read, list or even stat it, although the entries that
normally allow it are still there. After the entry is removed it can again. This was
measured on Windows Server 2022; Microsoft documents only that an object without a label
counts as Medium and by default refuses *writes* from below. Two rules follow:

- Before the first Low integrity child starts, this run's grants are removed
  (:func:`launch_failed`, :func:`select`), the one on the work folder of a child that could
  not be launched (:meth:`Container.start`), and those a crashed run left (:func:`sweep`).
- Nothing that another copy of the application needs gets a grant. The unpacked child
  reopens the archive in its executable, so it is started from a private copy of it.

From source the Python installation itself is granted, so another copy that uses Low
integrity on the same installation can't work meanwhile; :func:`lockout` explains that.

**Never in the way.** One self-test per run (:mod:`preflight`) decides, before any
document is opened. If a step fails, the children use Low integrity as before. A
document that fails is *not* retried there: a crafted PDF could fail on purpose to get
the weaker sandbox.

**Language data from source.** Tesseract ignores a ``TESSDATA_PREFIX`` folder it can't see
and silently uses the data beside its executable. In the container it did that although
the folder itself was to be granted (run 51670829819). Children therefore get a copy in a
folder of this run, granted as a whole; the original keeps its permissions.

**Cleaning up.** Each run has its own container name. A journal in the temporary folder
is written before the first grant, so a later start can undo what a crash left behind.
"""

from __future__ import annotations

import atexit
import contextlib
import dataclasses
import importlib
import json
import logging
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import IO, Any, Protocol

import psutil

from searchify_pdf.engines import sandbox, win32_container
from searchify_pdf.engines.win32_container import MODIFY, READ_EXECUTE, ContainerError

log = logging.getLogger(__name__)

APPCONTAINER = "appcontainer"
LPAC = "lpac"
LOW = "low"
# How long documents that already run in a container given up may take to finish: the
# default time limit of a document.
DRAIN_SECONDS = 1800.0
# PyInstaller reuses the unpacked folder only in a process whose own path equals this.
_ARCHIVE_ENV = "_PYI_ARCHIVE_FILE"
PREFLIGHT_TIMEOUT_SECONDS = 120.0  # a virus scanner may read the whole bundle first
_JOURNAL_PREFIX = "searchify-pdf-container-"
_DATA_PREFIX = "searchify-pdf-data-"
_NAME = re.compile(r"SearchifyPDF\.Parser\.[0-9]+\.[0-9a-f]{16}")


class Process(Protocol):
    """The part of :class:`subprocess.Popen` the engine and the PDF service use."""

    @property
    def pid(self) -> int: ...
    @property
    def returncode(self) -> int | Any: ...
    @property
    def stdin(self) -> IO[bytes] | None: ...
    @property
    def stdout(self) -> IO[bytes] | None: ...
    def poll(self) -> int | None: ...
    def wait(self, timeout: float | None = None) -> int: ...
    def kill(self) -> None: ...


class Api(Protocol):
    """What :class:`win32_container.Win32` offers; tests use a fake."""

    def create_profile(self, name: str) -> int: ...
    def derive_sid(self, name: str) -> int: ...
    def delete_profile(self, name: str) -> None: ...
    def free_sid(self, sid: int) -> None: ...
    def grant(self, path: Path, sid: int, rights: int) -> None: ...
    def revoke(self, path: Path, sid: int) -> None: ...
    def inheritable(self, fd: int) -> int: ...
    def close(self, handle: int) -> None: ...
    def launch(
        self,
        sid: int,
        command: Sequence[str],
        command_line: str,
        *,
        env: Mapping[str, str],
        cwd: Path,
        std_handles: tuple[int, int, int],
        extra_handles: Sequence[int] = (),
        lpac: bool = False,
    ) -> tuple[int, int]: ...
    def wait(self, process: int, milliseconds: int) -> int | None: ...
    def terminate(self, process: int) -> None: ...


WAIT_POLL_SECONDS = 0.02


class ContainedProcess:
    """A process in the container, used like :class:`subprocess.Popen`."""

    def __init__(
        self,
        api: Api,
        handle: int,
        pid: int,
        stdin: IO[bytes] | None = None,
        stdout: IO[bytes] | None = None,
    ) -> None:
        self._api, self._handle = api, handle
        self._lock = threading.Lock()  # the service's timer kills from another thread
        self.pid, self.stdin, self.stdout = pid, stdin, stdout
        self.returncode: int | None = None

    def _check(self) -> int | None:
        with self._lock:
            if self.returncode is None:
                self.returncode = self._api.wait(self._handle, 0)
                if self.returncode is not None:
                    self._api.close(self._handle)
            return self.returncode

    def poll(self) -> int | None:
        return self._check()

    def wait(self, timeout: float | None = None) -> int:
        deadline = None if timeout is None else time.monotonic() + timeout
        # Sleep without the lock: a thread that takes it again at once may never let the
        # one in that wants to kill the process.
        while (code := self._check()) is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("contained process", timeout or 0.0)
            time.sleep(WAIT_POLL_SECONDS)
        return code

    def kill(self) -> None:
        with self._lock:
            if self.returncode is None:
                self._api.terminate(self._handle)


class Container:
    """One container identity with its grants, for the lifetime of the application."""

    def __init__(self, api: Api, layer: str, journal_dir: Path) -> None:
        self.api, self.layer = api, layer
        pid = os.getpid()
        self.name = f"SearchifyPDF.Parser.{pid}.{secrets.token_hex(8)}"
        self.journal = journal_dir / f"{_JOURNAL_PREFIX}{self.name}.json"
        self.data = journal_dir / f"{_DATA_PREFIX}{self.name}"  # removed with the container
        self.executable: Path | None = None  # started instead of the application's own
        self.env: dict[str, str] = {}  # what children get instead of the application's value
        self.refused: list[str] = []
        self._targets: list[Path] = []
        self._lock = threading.Lock()
        self._uses = 0
        self._retired = self._closed = False
        self._workers: list[ContainedProcess] = []  # each ends with its document
        self._services: list[ContainedProcess] = []  # run until told to stop
        self._record()  # before the profile exists, so a crash can't leave it unnoticed
        try:
            self.sid = api.create_profile(self.name)
        except OSError:
            self.journal.unlink(missing_ok=True)
            raise

    def _record(self) -> None:
        content = {
            "name": self.name,
            "pid": os.getpid(),
            "started": psutil.Process().create_time(),
            "targets": [str(path) for path in self._targets],
        }
        self.journal.write_text(json.dumps(content), encoding="utf-8")

    def grant_runtime(self, path: Path) -> None:
        """Let the container read ``path`` until :meth:`close`. A refusal is only logged:
        the files may be readable anyway (Program Files), and the self-test finds out."""
        self._targets.append(path)
        self._record()
        try:
            self.api.grant(path, self.sid, READ_EXECUTE)
        except OSError as exc:
            log.info("sandbox: no container grant on %s: %s", path, exc)
            self.refused.append(f"{path}: {exc}")

    def _data_folder(self) -> Path:
        if not self.data.exists():
            self.data.mkdir(mode=0o700)
            self.grant_runtime(self.data)  # first, so the copies inherit it
        return self.data

    def copy_executable(self, executable: Path) -> None:
        """Start children from their own copy, so the original keeps its permissions."""
        copy = self._data_folder() / executable.name
        shutil.copyfile(executable, copy)
        self.executable = copy
        self.env[_ARCHIVE_ENV] = str(copy)  # or each child would unpack everything again

    def copy_language_data(self, folder: Path) -> None:
        """Give the children their own copy of a ``TESSDATA_PREFIX`` folder."""
        copy = self._data_folder() / "tessdata"
        shutil.copytree(folder, copy, copy_function=shutil.copyfile)
        self.env["TESSDATA_PREFIX"] = str(copy)

    @contextlib.contextmanager
    def in_use(self) -> Iterator[None]:
        """Keep the grants for a launch or a request; refused once the container is given up."""
        with self._lock:
            if self._retired:
                raise ContainerError("using a container that was given up", 0)
            self._uses += 1
        try:
            yield
        finally:
            with self._lock:
                self._uses -= 1

    def start(
        self,
        command: Callable[[list[int]], list[str]],
        *,
        env: Mapping[str, str],
        workdir: Path,
        output: IO[bytes] | None = None,
        errors: IO[bytes] | None = None,
        files: Sequence[IO[bytes]] = (),
    ) -> ContainedProcess:
        """Start a child that may write only to ``workdir``.

        With ``output``, stdout and stderr go there and stdin is empty; without it, stdin
        and stdout are pipes and stderr goes to ``errors`` or is dropped. ``files`` are
        passed on as open handles, whose numbers ``command`` receives.
        """
        with self.in_use(), contextlib.ExitStack() as cleanup:
            self.api.grant(workdir, self.sid, MODIFY)  # goes away with the folder

            def closing(fd: int) -> int:
                cleanup.callback(os.close, fd)
                return fd

            def inheritable(fd: int) -> int:
                handle = self.api.inheritable(fd)
                cleanup.callback(self.api.close, handle)
                return handle

            null = closing(os.open(os.devnull, os.O_RDWR))
            stdin = stdout = None
            if output is not None:
                fds = (null, output.fileno(), output.fileno())
            else:
                child_in, parent_in = os.pipe()
                closing(child_in)
                stdin = os.fdopen(parent_in, "wb")
                parent_out, child_out = os.pipe()
                closing(child_out)
                stdout = os.fdopen(parent_out, "rb")
                fds = (child_in, child_out, errors.fileno() if errors is not None else null)
            try:
                std = (inheritable(fds[0]), inheritable(fds[1]), inheritable(fds[2]))
                extra = [inheritable(file.fileno()) for file in files]
                argv = command(extra)
                if self.executable is not None:
                    argv = [str(self.executable), *argv[1:]]
                own = dict(self.env)
                if Path(env.get("TESSDATA_PREFIX") or "").is_relative_to(workdir):
                    own.pop("TESSDATA_PREFIX", None)  # made for this run, with language packs
                handle, pid = self.api.launch(
                    self.sid,
                    argv,
                    subprocess.list2cmdline(argv),
                    env={**env, **own, sandbox.CONTAINER_ENV: self.layer},
                    cwd=workdir,
                    std_handles=std,
                    extra_handles=extra,
                    lpac=self.layer == LPAC,
                )
            except BaseException:
                for stream in (stdin, stdout):
                    if stream is not None:
                        stream.close()
                # The caller starts a Low integrity child in the same folder next, and
                # the grant would lock that out.
                try:
                    self.api.revoke(workdir, self.sid)
                except OSError as exc:
                    log.info("sandbox: cannot remove the container grant on a work folder: %s", exc)
                raise
            process = ContainedProcess(self.api, handle, pid, stdin, stdout)
            with self._lock:
                group = self._services if output is None else self._workers
                group[:] = [*filter(_alive, group), process]
        return process

    def _busy(self) -> bool:
        with self._lock:
            return self._uses > 0 or any(map(_alive, self._workers))

    def retire(self, seconds: float = 0.0) -> bool:
        """Let nothing new in, wait for what still runs, then undo everything.

        A worker ends with its document and a PDF service with its request; both get up to
        ``seconds``. An idle service is then ended, its client starts a new one. False if
        something could not be undone; it may be called again.
        """
        with self._lock:
            self._retired = True
        deadline = time.monotonic() + seconds
        while self._busy() and time.monotonic() < deadline:
            time.sleep(0.05)
        for service in filter(_alive, self._services):
            service.kill()
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                service.wait(5)  # Windows can't delete the program of a running process
        return self.close()

    def close(self) -> bool:
        """Undo everything; what fails stays in the journal for the next try."""
        if not self._closed and _undo(
            self.api, self.name, self.sid, self._targets, self.journal.parent
        ):
            self.journal.unlink(missing_ok=True)
            self.api.free_sid(self.sid)
            self._closed = True
        return self._closed


def _alive(process: ContainedProcess) -> bool:
    try:
        return process.poll() is None
    except OSError:
        return False  # can't be waited for


def _undo(api: Api, name: str, sid: int, targets: Sequence[Path], journal_dir: Path) -> bool:
    data = journal_dir / f"{_DATA_PREFIX}{name}"  # from the checked name, never from a journal
    shutil.rmtree(data, ignore_errors=True)
    done = not data.exists()
    for path in targets:
        if path.exists():
            try:
                api.revoke(path, sid)
            except OSError as exc:
                log.info("sandbox: cannot remove the container grant on %s: %s", path, exc)
                done = False
    try:
        api.delete_profile(name)
    except OSError as exc:
        log.info("sandbox: cannot delete the container profile: %s", exc)
        done = False
    return done


def _running(pid: int, started: float) -> bool:
    try:
        return abs(psutil.Process(pid).create_time() - started) < 2
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return True  # exists but can't be queried: leave its container alone


def sweep(api: Api, journal_dir: Path) -> None:
    """Remove grants and profiles of runs that ended without cleaning up."""
    for journal in journal_dir.glob(f"{_JOURNAL_PREFIX}*.json"):
        try:
            content = json.loads(journal.read_text(encoding="utf-8"))
            name, targets = str(content["name"]), [Path(str(p)) for p in content["targets"]]
            if not _NAME.fullmatch(name) or _running(int(content["pid"]), content["started"]):
                continue
            sid = api.derive_sid(name)
            try:
                if _undo(api, name, sid, targets, journal_dir):
                    journal.unlink()
            finally:
                api.free_sid(sid)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.info("sandbox: cannot clean up after %s: %s", journal.name, exc)


def lockout() -> str:
    """Why a Low integrity child may not have been able to read the runtime, or ``""``.

    For the diagnostic text of a failure: a container's grants on this runtime, held by
    another running copy or left because they couldn't be removed, shut the child out.
    """
    if platform.system() != "Windows":
        return ""
    runtime = {Path(p).resolve() for p in (sys.executable, sys.prefix, sys.base_prefix)}
    for journal in Path(tempfile.gettempdir()).glob(f"{_JOURNAL_PREFIX}*.json"):
        try:
            content = json.loads(journal.read_text(encoding="utf-8"))
            targets, pid = [Path(str(p)) for p in content["targets"]], int(content["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if any(own.is_relative_to(target) for own in runtime for target in targets):
            return (
                f"Searchify PDF (process {pid}) has opened this Python installation to an "
                "AppContainer. Until that ends, Windows refuses it to parsers at Low "
                "integrity, which may be why this failed. Close that copy and try again."
            )
    return ""


def runtime_targets(explicit: bool) -> list[Path] | None:
    """What the children must be able to read, or None where granting isn't appropriate."""
    if getattr(sys, "frozen", False):
        bundle = Path(getattr(sys, "_MEIPASS", ""))
        if not bundle.name.startswith("_MEI"):
            return None  # not a folder unpacked for this run only
        targets = [bundle.resolve()]
    elif explicit:
        import searchify_pdf

        # Importing a package lists the folder it is in (src/ or site-packages).
        packages = Path(searchify_pdf.__file__).parent.parent
        targets = [Path(sys.prefix), Path(sys.base_prefix), packages]
        targets = [path.resolve() for path in targets]
    else:
        return None
    home = Path.home().resolve()
    if any(str(path).startswith("\\\\") for path in targets):
        return None  # a network share: its permissions aren't ours to change
    if any(path == home or path in home.parents for path in targets):
        return None
    return list(dict.fromkeys(targets))


@dataclasses.dataclass(frozen=True, slots=True)
class Selection:
    container: Container | None
    note: str  # why this layer, for diagnostics


def _load_api() -> Api:  # pragma: no cover - Windows only
    return win32_container.load()


def _preflight(container: Container) -> str:
    preflight = importlib.import_module("searchify_pdf.engines.preflight")
    return str(preflight.problem(container))


def select(
    api_factory: Callable[[], Api] = _load_api,
    check: Callable[[Container], str] = _preflight,
) -> Selection:
    """Set up and test the container; never raises."""
    if platform.system() != "Windows":
        return Selection(None, "")
    journal_dir = Path(tempfile.gettempdir())
    api, trouble = None, ""
    try:
        api = api_factory()
        sweep(api, journal_dir)  # whatever the setting: leftovers lock Low integrity out
    except Exception as exc:  # whatever goes wrong here must not stop a conversion
        trouble = f"{type(exc).__name__}: {exc}"
        log.info("sandbox: cannot look for leftovers: %s", trouble)
    setting = os.environ.get(sandbox.DISABLE_ENV, "").lower()
    explicit = setting in {APPCONTAINER, LPAC}
    if setting in {"off", "0", "false", "no", sandbox.ALLOW_READS, LOW}:
        return Selection(None, f"{sandbox.DISABLE_ENV}={setting}")
    targets = runtime_targets(explicit)
    if targets is None:
        return Selection(None, "no container: the runtime isn't in a folder of its own")
    if api is None:
        return Selection(None, f"container unavailable: {trouble}")
    container = None
    try:
        container = Container(api, LPAC if setting == LPAC else APPCONTAINER, journal_dir)
        for path in targets:
            container.grant_runtime(path)
        if getattr(sys, "frozen", False):
            container.copy_executable(Path(sys.executable))
        tessdata = Path(os.environ.get("TESSDATA_PREFIX") or "")
        if explicit and tessdata.is_absolute() and tessdata.is_dir():
            container.copy_language_data(tessdata)  # a one-file build brings its own
        trouble = check(container)
    except Exception as exc:  # whatever goes wrong here must not stop a conversion
        trouble = f"{type(exc).__name__}: {exc}"
    refused = "".join(f"; not granted: {item}" for item in container.refused) if container else ""
    if not trouble:
        return Selection(container, f"self-test passed{refused}")
    if container is not None and not container.retire():
        _retired.append(container)
    return Selection(None, f"container unavailable{refused}: {trouble}")


_lock = threading.RLock()  # the self-test inside selection() may report a failed launch
_retired: list[Container] = []  # given up, but not completely undone yet
_selection: Selection | None = None


def selection() -> Selection:
    """This run's choice, made on first use."""
    global _selection
    with _lock:
        if _selection is None:
            _selection = select()
            if _selection.note:
                layer = "no sandbox" if sandbox.switched_off() else "low integrity"
                if _selection.container:
                    layer = _selection.container.layer
                log.info("sandbox: %s for parsers (%s)", layer, _selection.note)
        return _selection


def active() -> Container | None:
    return selection().container


def launch_failed(container: Container, error: ContainerError) -> None:
    """``container`` can't start processes any more: use Low integrity from now on.

    Only for failed launches. Nothing has read a document then, so no document can
    cause it.

    Returns when the grants are gone, because they would lock a Low integrity child out.
    Documents already running in the container finish first: ending them would fail them
    for no fault of theirs, and taking the grants away would do the same less clearly.
    Everybody else who asks for the layer waits here too, so nobody starts too early.
    A worker still running after ``DRAIN_SECONDS`` loses its grants and may fail.
    """
    global _selection
    with _lock:
        if _selection is not None and _selection.container is container:
            log.info("sandbox: container given up: %s", error)
            _selection = Selection(None, f"container given up: {error}")
        if not container.retire(DRAIN_SECONDS) and container not in _retired:
            _retired.append(container)


def close() -> None:
    """Undo this run's grants. Registered on import, so it runs after the PDF service's
    own exit handler, which is registered later."""
    global _selection
    with _lock:
        current, _selection = _selection, None
        containers = [*_retired, *([current.container] if current and current.container else [])]
        _retired.clear()
    for container in containers:
        container.retire()


atexit.register(close)
