# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Swap, restart, rollback and recovery of the self-update (#2, ADR 0019).

The started "new version" is a fake here; tests/integration/test_self_update.py restarts
real processes.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import psutil
import pytest

from searchify_pdf import __main__ as entry
from searchify_pdf.storage.locks import FileLock
from searchify_pdf.updater import download, service, swap
from searchify_pdf.updater.problems import UpdateError, UpdateProblem
from searchify_pdf.updater.service import SelfUpdater
from searchify_pdf.updater.swap import Layout, PosixSwap, WindowsSwap
from tests.updatekit import Release, installation, new_key

OLD, NEW = b"old executable", b"new executable"
STRATEGIES = [PosixSwap(), WindowsSwap()]


@pytest.fixture
def app(tmp_path: Path) -> Path:
    """The installed executable, with settings beside it."""
    folder = tmp_path / "Apps folder"
    folder.mkdir()
    exe = folder / "searchify-pdf"
    exe.write_bytes(OLD)
    exe.chmod(0o750)
    (folder / "searchify-pdf.settings.json").write_text("{}")
    return exe


def names(app: Path) -> list[str]:
    return sorted(p.name for p in app.parent.iterdir())


UNTOUCHED = ["searchify-pdf", "searchify-pdf.settings.json"]


class Started:
    """The started new version: runs ``on_start`` and then reports ``code``."""

    def __init__(self, on_start: Callable[[], None] = lambda: None, code: int | None = None):
        self.on_start, self.code = on_start, code
        self.command: list[str] = []
        self.env: dict[str, str] = {}

    def __call__(self, command: Sequence[str], env: Mapping[str, str]) -> Started:
        self.command, self.env = list(command), dict(env)
        self.on_start()
        return self

    def poll(self) -> int | None:
        return self.code


def make(app: Path, release: Release, **options: Any) -> SelfUpdater:
    here = installation(**{"executable": app, **options.pop("here", {})})
    layout = Layout(app)
    defaults: dict[str, Any] = {
        "trusted_keys": [release.public],
        "opener": release,
        "starter": Started(lambda: swap.confirm_started(layout, release.version)),
        "others": lambda exe: [],
        "sleep": lambda seconds: None,
    }
    return SelfUpdater(here, **{**defaults, **options})


def problem_of(call: Callable[..., Any], *args: Any) -> UpdateError:
    with pytest.raises(UpdateError) as caught:
        call(*args)
    return caught.value


# ---------------------------------------------------------------------- the whole flow
def test_update_replaces_the_executable_and_nothing_else(app: Path) -> None:
    release = Release("1.1.0", NEW)
    started = Started(lambda: swap.confirm_started(Layout(app), "1.1.0"))
    updater = make(app, release, starter=started)
    assert updater.problem() is None
    seen: list[tuple[int, int]] = []
    updater.stage("1.1.0", progress=lambda done, total: seen.append((done, total)))
    assert app.read_bytes() == OLD and seen == [(len(NEW), len(NEW))]
    updater.install(["--flag"])
    assert app.read_bytes() == NEW and names(app) == UNTOUCHED
    if os.name == "posix":
        assert app.stat().st_mode & 0o777 == 0o750
    assert started.command == [str(app), "--flag"]
    assert started.env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert [url.rsplit("/", 1)[1] for url in release.requested] == [
        "SHA256SUMS",
        "SHA256SUMS.sig",
        release.name,
    ]


def test_unavailable_without_a_key_in_this_build(app: Path) -> None:
    updater = SelfUpdater(installation(app), trusted_keys=())
    assert updater.problem() is UpdateProblem.NOT_CONFIGURED
    assert problem_of(updater.stage, "9.0.0").problem is UpdateProblem.NOT_CONFIGURED
    assert names(app) == UNTOUCHED


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"frozen": False}, UpdateProblem.NOT_PACKAGED),
        ({"appimage": True}, UpdateProblem.NOT_PACKAGED),
        ({"machine": "riscv64"}, UpdateProblem.UNSUPPORTED_PLATFORM),
        ({"system": "FreeBSD"}, UpdateProblem.UNSUPPORTED_PLATFORM),
        (
            {
                "system": "Darwin",
                "machine": "arm64",
                "executable": Path("/A/S.app/Contents/MacOS/s"),
            },
            UpdateProblem.UNSUPPORTED_PLATFORM,
        ),
        ({"executable": Path("/no/such/folder/app")}, UpdateProblem.FOLDER_NOT_WRITABLE),
    ],
)
def test_installations_that_cannot_update(
    app: Path, changes: dict[str, Any], expected: UpdateProblem
) -> None:
    updater = make(app, Release("1.1.0", NEW), here=changes)
    assert updater.problem() is expected


@pytest.mark.parametrize("version", ["1.0.0", "0.9.9", "1.1.0-alpha.1", "latest"])
def test_downgrade_and_unusable_versions_are_refused(app: Path, version: str) -> None:
    release = Release(version, NEW)
    error = problem_of(make(app, release).stage, version)
    assert error.problem is UpdateProblem.NOT_NEWER and release.requested == []


def _tamper_file(release: Release) -> None:
    release.files[release.name] = b"evil executable"


def _tamper_sums(release: Release) -> None:
    evil = b"evil executable"
    release.files[release.name] = evil
    digest = hashlib.sha256(evil).hexdigest()
    release.files["SHA256SUMS"] = f"{digest}  {release.name}\n".encode()


def _wrong_key(release: Release) -> None:
    release.sign(new_key()[0])


def _unsigned(release: Release) -> None:
    del release.files["SHA256SUMS.sig"]


def _older_release_under_a_new_number(release: Release) -> None:
    """Version confusion: a genuine, signed old release offered as 1.1.0."""
    release.files["SHA256SUMS"] = release.files["SHA256SUMS"].replace(b"1.1.0", b"0.9.0")
    release.sign()


@pytest.mark.parametrize(
    ("tamper", "expected", "executable_requested"),
    [
        (_tamper_file, UpdateProblem.BAD_CHECKSUM, True),
        (_tamper_sums, UpdateProblem.BAD_SIGNATURE, False),
        (_wrong_key, UpdateProblem.BAD_SIGNATURE, False),
        (_unsigned, UpdateProblem.DOWNLOAD_FAILED, False),
        (_older_release_under_a_new_number, UpdateProblem.NOT_IN_RELEASE, False),
    ],
)
def test_untrusted_releases_change_nothing(
    app: Path,
    tamper: Callable[[Release], None],
    expected: UpdateProblem,
    executable_requested: bool,
) -> None:
    release = Release("1.1.0", NEW)
    tamper(release)
    updater = make(app, release)
    assert problem_of(updater.stage, "1.1.0").problem is expected
    assert any(url.endswith(release.name) for url in release.requested) is executable_requested
    assert app.read_bytes() == OLD and names(app) == UNTOUCHED
    with pytest.raises(RuntimeError):
        updater.install()


def test_leftover_download_is_replaced_and_discard_cleans_up(app: Path) -> None:
    layout = Layout(app)
    layout.staged.write_bytes(b"half")
    updater = make(app, Release("1.1.0", NEW))
    updater.stage("1.1.0")
    assert layout.staged.read_bytes() == NEW and layout.lock.exists()
    second = make(app, Release("1.1.0", NEW))
    assert problem_of(second.stage, "1.1.0").problem is UpdateProblem.IN_PROGRESS
    second.discard()  # does not own anything
    assert layout.staged.exists()
    updater.discard()
    assert names(app) == UNTOUCHED


def test_folder_problems_while_staging(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    updater = make(app, Release("1.1.0", NEW))

    def denied(self: FileLock) -> bool:
        raise PermissionError(errno.EACCES, "denied")

    with monkeypatch.context() as patch:
        patch.setattr(FileLock, "acquire", denied)
        assert problem_of(updater.stage, "1.1.0").problem is UpdateProblem.WRITE_FAILED
    Layout(app).staged.mkdir()  # cannot be unlinked
    assert problem_of(updater.stage, "1.1.0").problem is UpdateProblem.WRITE_FAILED
    assert app.read_bytes() == OLD


def test_cancel_while_staging(app: Path) -> None:
    cancel = threading.Event()
    updater = make(app, Release("1.1.0", NEW))
    with pytest.raises(UpdateError) as caught:
        updater.stage("1.1.0", cancel=cancel, progress=lambda done, total: cancel.set())
    assert caught.value.problem is UpdateProblem.CANCELLED and names(app) == UNTOUCHED


def test_other_running_copies_stop_the_swap(app: Path) -> None:
    updater = make(app, Release("1.1.0", NEW), others=lambda exe: [4242])
    updater.stage("1.1.0")
    assert problem_of(updater.install).problem is UpdateProblem.OTHER_INSTANCE
    assert app.read_bytes() == OLD and names(app) == UNTOUCHED


@pytest.mark.skipif(os.name == "nt", reason="copies a small system program")
def test_other_instances_finds_only_copies_of_this_file(tmp_path: Path) -> None:
    program = shutil.which("sleep")
    assert program is not None
    copy = (tmp_path / "sleep").resolve()
    shutil.copyfile(program, copy)  # copy2 would copy the protected flags of macOS too
    copy.chmod(0o755)
    # Started through a shell that exits, so it is not in this process's own family.
    out = subprocess.run(
        ["sh", "-c", '"$0" 5 >/dev/null 2>&1 & echo $!', str(copy)],
        capture_output=True,
        text=True,
        check=True,
    )
    for _ in range(100):
        found = service.other_instances(copy)
        if found:
            break
        threading.Event().wait(0.02)
    assert found == [int(out.stdout)]
    child = subprocess.Popen([str(copy), "0.2"])
    try:
        assert child.pid not in service.other_instances(copy)
    finally:
        child.wait()
    assert service.other_instances(tmp_path / "unused") == []


def test_other_instances_when_the_system_hides_foreign_processes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Linux with ``hidepid=1``: asking about another user's process is refused."""
    copy = tmp_path / "app"

    class Process:
        def __init__(self, pid: int, parent: Process | None, exe: Path | None = copy) -> None:
            self.pid, self._parent = pid, parent
            self.info = {"pid": pid, "exe": None if exe is None else str(exe)}

        def parent(self) -> Process:
            if self._parent is None:
                raise psutil.AccessDenied(self.pid)
            return self._parent

        def parents(self) -> list[Process]:
            raise psutil.AccessDenied(self.pid)

        def children(self, recursive: bool = False) -> list[Process]:
            raise psutil.AccessDenied(self.pid)

    shell = Process(4001, None, None)
    launcher = Process(4002, shell)
    me = Process(4003, launcher)
    worker = Process(4005, Process(4004, me))
    other = Process(4006, shell)
    monkeypatch.setattr(psutil, "Process", lambda: me)
    monkeypatch.setattr(
        psutil, "process_iter", lambda attrs: iter([shell, launcher, me, worker, other])
    )
    assert service.other_instances(copy) == [4006]


# ------------------------------------------------------------------- failing new version
@pytest.mark.parametrize("system", ["Linux", "Windows"])
def test_new_version_that_ends_early_is_rolled_back(app: Path, system: str) -> None:
    here = {"system": system, "machine": "x86_64" if system == "Linux" else "AMD64"}
    name = "" if system == "Linux" else "searchify-pdf-1.1.0-windows-x86_64.exe"
    during: list[bytes] = []
    started = Started(lambda: during.append(app.read_bytes()), code=3)
    updater = make(app, Release("1.1.0", NEW, name=name), here=here, starter=started)
    updater.stage("1.1.0")
    error = problem_of(updater.install)
    assert (error.problem, error.detail) == (UpdateProblem.ROLLED_BACK, "exit code 3")
    assert during == [NEW]
    assert app.read_bytes() == OLD and names(app) == UNTOUCHED


def test_new_version_that_cannot_be_started_is_rolled_back(app: Path) -> None:
    def starter(command: Sequence[str], env: Mapping[str, str]) -> Started:
        raise OSError(errno.ENOEXEC, "Exec format error")

    updater = make(app, Release("1.1.0", NEW), starter=starter)
    updater.stage("1.1.0")
    assert problem_of(updater.install).problem is UpdateProblem.ROLLED_BACK
    assert app.read_bytes() == OLD and names(app) == UNTOUCHED


def test_confirmation_just_before_the_new_version_ends(app: Path) -> None:
    class Quick(Started):
        def poll(self) -> int | None:
            swap.confirm_started(Layout(app), "1.1.0")
            return 0

    updater = make(app, Release("1.1.0", NEW), starter=Quick())
    updater.stage("1.1.0")
    updater.install()
    assert app.read_bytes() == NEW and names(app) == UNTOUCHED


def test_slow_new_version_keeps_the_previous_one(app: Path) -> None:
    ticks = iter(range(1000))
    updater = make(
        app,
        Release("1.1.0", NEW),
        starter=Started(),
        clock=lambda: float(next(ticks)),
        start_seconds=5,
    )
    updater.stage("1.1.0")
    error = problem_of(updater.install)
    layout = Layout(app)
    assert error.problem is UpdateProblem.UNCONFIRMED and str(layout.previous) in error.detail
    assert app.read_bytes() == NEW and layout.previous.read_bytes() == OLD
    swap.confirm_started(layout, "1.1.0")  # it does start in the end
    assert names(app) == UNTOUCHED


@pytest.mark.parametrize("ended", [False, True], ids=["unconfirmed", "rollback failed"])
def test_retry_after_an_uncertain_swap_keeps_the_working_version(
    app: Path, monkeypatch: pytest.MonkeyPatch, ended: bool
) -> None:
    """The old window still runs, but its file is the new version already."""

    def restore(self: PosixSwap, layout: Layout) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(PosixSwap, "restore", restore)
    layout, release = Layout(app), Release("1.1.0", NEW)
    options: dict[str, Any] = {"starter": Started(code=1 if ended else None), "start_seconds": -1}
    first = make(app, release, **options)
    first.stage("1.1.0")
    problem_of(first.install)
    assert layout.previous.read_bytes() == OLD and layout.journal.exists()
    release.requested.clear()
    error = problem_of(make(app, release, **options).stage, "1.1.0")
    assert error.problem is UpdateProblem.UNCONFIRMED and str(layout.previous) in error.detail
    assert release.requested == [] and not layout.lock.exists()
    assert layout.previous.read_bytes() == OLD and layout.journal.exists()


def test_failed_rollback_names_the_kept_file(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def restore(self: PosixSwap, layout: Layout) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(PosixSwap, "restore", restore)
    updater = make(app, Release("1.1.0", NEW), starter=Started(code=1))
    updater.stage("1.1.0")
    error = problem_of(updater.install)
    assert error.problem is UpdateProblem.ROLLBACK_FAILED
    assert str(Layout(app).previous) in error.detail
    assert Layout(app).previous.read_bytes() == OLD and Layout(app).journal.exists()


# -------------------------------------------------------------------------------- swap
def test_layout_names() -> None:
    plain, windows = Layout(Path("/a/app-1.0.0")), Layout(Path("/a/App.EXE"))
    assert plain.previous.name == "app-1.0.0.before-update"
    assert windows.previous.name == "App.before-update.EXE"
    assert Layout.of_previous(plain.previous) == plain
    assert Layout.of_previous(windows.previous) == windows
    assert Layout.of_previous(plain.target) is None
    assert Layout.of_previous(Path("/a/.before-update")) is None


def test_strategy_for() -> None:
    assert isinstance(swap.strategy_for("Linux", Path("/a/b")), PosixSwap)
    assert isinstance(swap.strategy_for("Darwin", Path("/a/b")), PosixSwap)
    assert isinstance(swap.strategy_for("Windows", Path("/a/b.exe")), WindowsSwap)


def test_swap_without_hard_links_copies(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout = Layout(app)

    def no_link(source: Path, destination: Path) -> None:
        raise OSError(errno.EPERM, "not supported")

    monkeypatch.setattr(swap.os, "link", no_link)
    layout.staged.write_bytes(NEW)
    PosixSwap().swap(layout)
    assert app.read_bytes() == NEW and layout.previous.read_bytes() == OLD
    layout.staged.write_bytes(b"newer")

    def full(source: Path, destination: Path) -> None:
        destination.write_bytes(b"part")
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(swap.shutil, "copy2", full)
    with pytest.raises(OSError, match="full"):
        PosixSwap().swap(layout)
    assert app.read_bytes() == NEW and not layout.previous.exists()


def test_macos_reports_missing_hard_links_with_its_own_error_number(
    app: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ENOTSUP and EOPNOTSUPP are the same number on Linux, but 45 and 102 on macOS."""
    with monkeypatch.context() as patch:
        patch.setattr(errno, "ENOTSUP", 45)
        patch.setattr(errno, "EOPNOTSUPP", 102)
        on_macos = runpy.run_path(str(swap.__file__))["NO_HARDLINK_ERRNOS"]
    monkeypatch.setattr(swap, "NO_HARDLINK_ERRNOS", on_macos)

    def no_link(source: Path, destination: Path) -> None:
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr(swap.os, "link", no_link)
    layout = Layout(app)
    layout.staged.write_bytes(NEW)
    PosixSwap().swap(layout)
    assert app.read_bytes() == NEW and layout.previous.read_bytes() == OLD


def test_disk_full_during_the_swap(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(source: Path, destination: Path) -> None:
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(swap.os, "link", full)
    updater = make(app, Release("1.1.0", NEW))
    updater.stage("1.1.0")
    assert problem_of(updater.install).problem is UpdateProblem.DISK_FULL
    assert app.read_bytes() == OLD and names(app) == UNTOUCHED


@pytest.mark.parametrize("undo_works", [True, False])
def test_windows_second_rename_fails(
    app: Path, monkeypatch: pytest.MonkeyPatch, undo_works: bool
) -> None:
    layout, real = Layout(app), os.replace

    def replace(source: Path, destination: Path) -> None:
        if source == layout.staged or (source == layout.previous and not undo_works):
            raise PermissionError(errno.EACCES, "scanner")
        real(source, destination)

    release = Release("1.1.0", NEW, name="searchify-pdf-1.1.0-windows-x86_64.exe")
    updater = make(app, release, here={"system": "Windows", "machine": "AMD64"})
    updater.stage("1.1.0")
    monkeypatch.setattr(swap.os, "replace", replace)
    assert problem_of(updater.install).problem is UpdateProblem.WRITE_FAILED
    if undo_works:
        assert app.read_bytes() == OLD and names(app) == UNTOUCHED
    else:  # the only copy and the journal stay, so starting that copy repairs it
        monkeypatch.undo()
        assert not app.exists()
        assert swap.restore_if_previous(layout.previous) == app
        assert app.read_bytes() == OLD and names(app) == UNTOUCHED


class PowerLoss(BaseException):
    """Stops the updating process at once; no cleanup code of it may count."""


@pytest.mark.parametrize("strategy", STRATEGIES, ids=["posix", "windows"])
@pytest.mark.parametrize("step", range(4))
def test_power_loss_between_steps(
    app: Path, monkeypatch: pytest.MonkeyPatch, strategy: swap.SwapStrategy, step: int
) -> None:
    """After any prefix of the file operations, some start leads to a working version."""
    layout, done = Layout(app), 0
    layout.staged.write_bytes(NEW)

    def limited(real: Callable[..., None]) -> Callable[..., None]:
        def call(*args: Any) -> None:
            nonlocal done
            if done == step:
                raise PowerLoss
            done += 1
            real(*args)

        return call

    with monkeypatch.context() as patch:
        patch.setattr(swap.os, "replace", limited(os.replace))
        patch.setattr(swap.os, "link", limited(os.link))
        with contextlib.suppress(PowerLoss):
            swap.write_journal(layout, "1.0.0", "1.1.0")
            strategy.swap(layout)
    if app.exists():
        running = app
    else:  # only Windows, between its two renames
        assert isinstance(strategy, WindowsSwap) and step == 2
        restored = swap.restore_if_previous(layout.previous)
        assert restored == app
        running = restored
    content = running.read_bytes()
    assert content == (NEW if step == 3 else OLD)
    swap.confirm_started(layout, "1.1.0" if content == NEW else "1.0.0")
    assert names(app) == UNTOUCHED and app.read_bytes() == content


# ------------------------------------------------------------------------ start-up hooks
def test_an_ordinary_start_writes_nothing(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FileLock, "acquire", lambda self: pytest.fail("lock taken"))
    swap.confirm_started(Layout(app), "1.0.0")
    assert names(app) == UNTOUCHED


def test_start_during_someone_elses_update_leaves_it_alone(app: Path) -> None:
    layout = Layout(app)
    lock = FileLock(layout.lock)
    assert lock.acquire()
    layout.staged.write_bytes(NEW)
    swap.write_journal(layout, "1.0.0", "1.1.0")
    before = names(app)
    swap.confirm_started(layout, "1.0.0")
    assert names(app) == before
    layout.previous.write_bytes(OLD)
    assert swap.restore_if_previous(layout.previous) is None
    lock.release()


def test_confirmation_keeps_the_previous_version_if_the_journal_stays(
    app: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout(app)
    layout.previous.write_bytes(OLD)
    swap.write_journal(layout, "1.0.0", "1.1.0")
    monkeypatch.setattr(swap, "remove", lambda path: None)
    swap.confirm_started(layout, "1.1.0")
    assert layout.previous.exists() and layout.journal.exists()


@pytest.mark.parametrize("content", ["", "[]", '{"to": 5}', '{"from": "1.0.0"}'])
def test_damaged_journal_is_cleared(app: Path, content: str) -> None:
    layout = Layout(app)
    layout.journal.write_text(content)
    assert swap.journal_target_version(layout) is None
    swap.confirm_started(layout, "1.0.0")
    assert names(app) == UNTOUCHED


def test_previous_version_started_by_hand(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout = Layout(app)
    layout.previous.write_bytes(OLD)
    app.write_bytes(NEW)
    assert swap.restore_if_previous(layout.previous) is None  # no update pending
    swap.write_journal(layout, "1.0.0", "1.1.0")
    assert swap.restore_if_previous(app) is None

    def in_use(source: Path, destination: Path) -> None:
        raise PermissionError("in use")

    with monkeypatch.context() as patch:
        patch.setattr(swap.os, "replace", in_use)
        assert swap.restore_if_previous(layout.previous) is None
    assert json.loads(layout.journal.read_text()) == {"from": "1.0.0", "to": "1.1.0"}
    assert swap.restore_if_previous(layout.previous) == app
    assert app.read_bytes() == OLD and names(app) == UNTOUCHED


def test_hooks_do_nothing_for_source_installations(app: Path) -> None:
    layout = Layout(app)
    layout.staged.write_bytes(NEW)
    here = installation(app, frozen=False)
    service.confirm_current_start(here)
    assert service.continue_as_restored([], here) is None
    assert layout.staged.exists()
    service.confirm_current_start(installation(app))
    assert names(app) == UNTOUCHED
    assert service.continue_as_restored([], installation(app)) is None


def test_hooks_tolerate_an_unreadable_folder(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*_: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(swap, "confirm_started", denied)
    monkeypatch.setattr(swap, "restore_if_previous", denied)
    service.confirm_current_start(installation(app))
    assert service.continue_as_restored([], installation(app)) is None


def test_entry_point_continues_with_the_restored_version(
    app: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    codes = iter([7, None])
    seen: list[Sequence[str]] = []

    def restored(arguments: Sequence[str]) -> int | None:
        seen.append(arguments)
        return next(codes)

    monkeypatch.setattr(service, "continue_as_restored", restored)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(Layout(app).previous))
    assert entry.BEFORE_UPDATE == swap.PREVIOUS
    assert entry.main(["--licenses"]) == 7 and capsys.readouterr().out == ""
    assert entry.main(["--licenses"]) == 0 and capsys.readouterr().out != ""
    monkeypatch.setattr(sys, "executable", str(app))
    assert entry.main(["--licenses"]) == 0
    assert seen == [["--licenses"], ["--licenses"]]


def test_start_process_passes_command_and_environment() -> None:
    code = "import os, sys; sys.exit(int(os.environ['CODE']) + len(sys.argv))"
    env = {**os.environ, "CODE": "3"}
    assert service.start_process([sys.executable, "-c", code, "x"], env).wait(30) == 5


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a #! script")
def test_restored_version_runs_with_the_same_arguments(app: Path) -> None:
    layout = Layout(app)
    layout.previous.write_text('#!/bin/sh\nexit "$1"\n')
    layout.previous.chmod(0o755)
    swap.write_journal(layout, "1.0.0", "1.1.0")
    assert service.continue_as_restored(["5"], installation(layout.previous)) == 5
    assert names(app) == UNTOUCHED


# ------------------------------------------------------------------------- environment
def test_fresh_environment(tmp_path: Path) -> None:
    own, tessdata = str(tmp_path / "bin"), str(tmp_path / "tessdata")
    env = {
        "PATH": os.pathsep.join([own, "/usr/bin"]),
        "TESSDATA_PREFIX": tessdata,
        "LD_LIBRARY_PATH": str(tmp_path),
        "LD_LIBRARY_PATH_ORIG": "/opt/lib",
    }
    assert service.fresh_environment(env, tmp_path) == {
        "PATH": "/usr/bin",
        "LD_LIBRARY_PATH": "/opt/lib",
        "PYINSTALLER_RESET_ENVIRONMENT": "1",
    }
    assert env["TESSDATA_PREFIX"] == tessdata
    kept = service.fresh_environment({"TESSDATA_PREFIX": "/mine"}, tmp_path)
    assert kept["TESSDATA_PREFIX"] == "/mine"
    assert service.fresh_environment({}, None) == {"PYINSTALLER_RESET_ENVIRONMENT": "1"}


def test_current_installation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    here = service.current_installation()
    assert not here.frozen and here.bundle is None
    assert here.executable == Path(sys.executable).resolve()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setenv("APPIMAGE", "/a/app.AppImage")
    packaged = SelfUpdater().installation
    assert packaged.frozen and packaged.appimage and packaged.bundle == tmp_path


def test_write_problem_codes() -> None:
    assert download.write_problem(OSError(errno.ENOSPC, "x")).problem is UpdateProblem.DISK_FULL
    assert download.write_problem(OSError(errno.EIO, "x")).problem is UpdateProblem.WRITE_FAILED
