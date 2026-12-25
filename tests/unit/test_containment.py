# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""AppContainer policy, self-test and fallback (#13, ADR 0016).

The logic runs against a fake Win32 API that starts ordinary processes. The tests at the
end use real Windows and run on the native runner only.
"""

from __future__ import annotations

import genericpath
import io
import json
import logging
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psutil
import pytest

from searchify_pdf.cli import main as cli
from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.settings import UiLanguage
from searchify_pdf.engines import containment, pdf_service, preflight, sandbox, worker
from searchify_pdf.engines.base import EngineRequest, OcrMode
from searchify_pdf.engines.containment import ContainedProcess, Container, Selection
from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine
from searchify_pdf.engines.pdf_service import PdfService, ServiceError
from searchify_pdf.engines.preflight import Report
from searchify_pdf.engines.win32_container import MODIFY, READ_EXECUTE, ContainerError
from tests import synthetic
from tests.textutil import all_text, contains_words


class FakeApi:
    """Records grants and starts real, unconfined processes with the given descriptors."""

    def __init__(self) -> None:
        self._acls: dict[Path, int] = {}
        self.profiles: set[str] = set()
        self.open: set[int] = set()
        self.freed = 0
        self.fail: set[str] = set()
        self.launches: list[dict[str, Any]] = []
        self.processes: dict[int, subprocess.Popen[bytes]] = {}

    @property
    def acls(self) -> dict[Path, int]:
        """What was granted; permissions go away with their file or folder."""
        return {path: rights for path, rights in self._acls.items() if path.exists()}

    def _may_fail(self, call: str) -> None:
        if call in self.fail:
            raise ContainerError(call, 5)

    def create_profile(self, name: str) -> int:
        self._may_fail("create_profile")
        self.profiles.add(name)
        return 1234

    def derive_sid(self, name: str) -> int:
        self._may_fail("derive_sid")
        return 1234

    def delete_profile(self, name: str) -> None:
        self._may_fail("delete_profile")
        self.profiles.discard(name)

    def free_sid(self, sid: int) -> None:
        self.freed += 1

    def grant(self, path: Path, sid: int, rights: int) -> None:
        self._may_fail("grant")
        self._acls[path] = rights

    def revoke(self, path: Path, sid: int) -> None:
        self._may_fail("revoke")
        self._acls.pop(path, None)

    def inheritable(self, fd: int) -> int:
        self._may_fail("inheritable")
        handle = os.dup(fd)
        self.open.add(handle)
        return handle

    def close(self, handle: int) -> None:
        if handle in self.open:
            self.open.remove(handle)
            os.close(handle)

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
    ) -> tuple[int, int]:
        self._may_fail("launch")
        self.launches.append({"command": list(command), "env": dict(env), "lpac": lpac})
        process = subprocess.Popen(
            command,
            env=env,
            cwd=cwd,
            stdin=std_handles[0],
            stdout=std_handles[1],
            stderr=std_handles[2],
            pass_fds=tuple(extra_handles),
        )
        handle = 100_000 + len(self.processes)
        self.processes[handle] = process
        return handle, process.pid

    def wait(self, process: int, milliseconds: int) -> int | None:
        try:
            return self.processes[process].wait(milliseconds / 1000)
        except subprocess.TimeoutExpired:
            return None

    def terminate(self, process: int) -> None:
        self.processes[process].kill()


posix_only = pytest.mark.skipif(os.name != "posix", reason="the fake passes file descriptors")
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="AppContainer is Windows-only")


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture(autouse=True)
def _own_selection(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test makes its own choice, without the grants of an earlier one."""
    containment.close()
    monkeypatch.setattr(containment, "_selection", None)
    monkeypatch.setattr(containment, "_retired", [])
    monkeypatch.delenv(sandbox.DISABLE_ENV, raising=False)
    yield
    containment.close()


@pytest.fixture
def container(api: FakeApi, tmp_path: Path) -> Container:
    return Container(api, containment.APPCONTAINER, tmp_path)


@pytest.fixture
def frozen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A one-file build on Windows: its unpacked folder and its executable."""
    bundle, executable = tmp_path / "_MEI00001234", tmp_path / "Downloads" / "searchify.exe"
    bundle.mkdir()
    executable.parent.mkdir()
    executable.touch()
    monkeypatch.setattr(containment.platform, "system", lambda: "Windows")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(executable))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return bundle.resolve(), executable.resolve()


# --- which layer ----------------------------------------------------------------------------
def test_other_systems_have_no_container(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(containment.platform, "system", lambda: "Linux")
    assert containment.select() == Selection(None, "")


def test_one_file_build_grants_only_folders_of_this_run(
    api: FakeApi, frozen: tuple[Path, Path], tmp_path: Path
) -> None:
    bundle, executable = frozen
    executable.write_bytes(b"program and archive")
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is not None and chosen.container.layer == "appcontainer"
    # Never the executable: other running copies of the application need it.
    assert api.acls == dict.fromkeys((bundle, chosen.container.data), READ_EXECUTE)
    copy = chosen.container.executable
    assert copy == chosen.container.data / executable.name
    assert copy.read_bytes() == b"program and archive"
    assert chosen.container.env == {"_PYI_ARCHIVE_FILE": str(copy)}
    chosen.container.close()
    assert not copy.exists() and executable.exists()
    assert not api.acls and not api.profiles and api.freed == 1
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.usefixtures("frozen")
def test_failed_self_test_undoes_everything(api: FakeApi, tmp_path: Path) -> None:
    chosen = containment.select(lambda: api, lambda _: "ocr: broken")
    assert chosen == Selection(None, "container unavailable: ocr: broken")
    assert not api.acls and not api.profiles and not list(tmp_path.glob("*.json"))


@pytest.mark.usefixtures("frozen")
def test_any_setup_failure_falls_back(api: FakeApi, tmp_path: Path) -> None:
    def no_api() -> containment.Api:
        raise AttributeError("no userenv")

    def crash(_: Container) -> str:
        raise RuntimeError("unexpected")

    assert containment.select(no_api).note.endswith("AttributeError: no userenv")
    assert "unexpected" in containment.select(lambda: api, crash).note
    api.fail = {"create_profile"}
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is None and "create_profile failed with 0x00000005" in chosen.note
    assert not api.acls and not list(tmp_path.glob("*.json"))


@pytest.mark.usefixtures("frozen")
def test_a_refused_grant_is_left_to_the_self_test(api: FakeApi) -> None:
    api.fail = {"grant"}  # e.g. Program Files, which containers can read anyway
    assert containment.select(lambda: api, lambda _: "").container is not None


@pytest.mark.usefixtures("frozen")
@pytest.mark.parametrize("value", ["off", "0", "false", "no", "allow-reads", "LOW"])
def test_settings_that_exclude_the_container(
    api: FakeApi, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(sandbox.DISABLE_ENV, value)
    journal = abandoned(api, tmp_path)  # would lock Low integrity out
    chosen = containment.select(lambda: api, lambda _: pytest.fail("no self-test"))
    assert chosen.container is None and value.lower() in chosen.note
    assert not api.acls and not journal.exists()

    def no_api() -> containment.Api:
        raise OSError("no userenv")

    assert containment.select(no_api) == chosen  # the clean-up is only an attempt


@pytest.mark.usefixtures("frozen")
@pytest.mark.parametrize(
    ("value", "layer"),
    [("off", "no sandbox"), ("NO", "no sandbox"), ("low", "low integrity")],
)
def test_the_log_does_not_promise_a_sandbox_that_is_off(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, value: str, layer: str
) -> None:
    monkeypatch.setenv(sandbox.DISABLE_ENV, value)
    caplog.set_level("INFO", "searchify_pdf")
    assert containment.active() is None
    assert f"sandbox: {layer} for parsers (SEARCHIFY_PDF_SANDBOX={value.lower()})" in caplog.text


@pytest.mark.usefixtures("frozen")
@pytest.mark.parametrize(
    ("value", "layer"), [("lpac", "lpac"), ("AppContainer", "appcontainer"), ("1", "appcontainer")]
)
def test_layer_setting(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, value: str, layer: str
) -> None:
    monkeypatch.setenv(sandbox.DISABLE_ENV, value)
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is not None and chosen.container.layer == layer


def test_source_runtime_is_only_granted_on_request(
    api: FakeApi, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(containment.platform, "system", lambda: "Windows")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent-home"))
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is None and "folder of its own" in chosen.note and not api.acls
    monkeypatch.setenv(sandbox.DISABLE_ENV, "appcontainer")
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is not None and not chosen.container.env
    packages = Path(containment.__file__).resolve().parents[2]  # what an import has to list
    assert {Path(sys.prefix).resolve(), packages} <= set(api.acls)
    chosen.container.close()


@pytest.fixture
def language_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Running from source on Windows, asked to use the container, with language data."""
    folder = tmp_path / ".cache" / "tessdata"
    (folder / "configs").mkdir(parents=True)
    (folder / "deu.traineddata").write_bytes(b"deu")
    (folder / "configs" / "hocr").write_bytes(b"x")
    monkeypatch.setattr(containment.platform, "system", lambda: "Windows")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent-home"))
    monkeypatch.setenv(sandbox.DISABLE_ENV, "appcontainer")
    monkeypatch.setenv("TESSDATA_PREFIX", str(folder))
    return folder


def test_children_get_their_own_copy_of_the_language_data(
    api: FakeApi, language_data: Path, tmp_path: Path
) -> None:
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is not None
    copy = Path(chosen.container.env["TESSDATA_PREFIX"])
    assert (copy / "deu.traineddata").read_bytes() == b"deu"
    assert (copy / "configs" / "hocr").exists()
    assert api.acls[copy.parent] == READ_EXECUTE  # Tesseract also looks at the parent
    assert not {language_data, language_data.parent} & set(api.acls)
    chosen.container.close()
    assert not copy.parent.exists() and language_data.exists()
    assert not list(tmp_path.glob("searchify-pdf-*"))


@pytest.mark.parametrize("value", ["", "relative", "/nonexistent-folder"])
@pytest.mark.usefixtures("language_data")
def test_unusable_language_folders_are_not_copied(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("TESSDATA_PREFIX", value)
    chosen = containment.select(lambda: api, lambda _: "")
    assert chosen.container is not None and not chosen.container.env
    chosen.container.close()


@posix_only
def test_children_see_the_copy(api: FakeApi, language_data: Path, tmp_path: Path) -> None:
    container = Container(api, containment.APPCONTAINER, tmp_path)
    container.copy_language_data(language_data)
    script = "import os; print(os.environ['TESSDATA_PREFIX'], end='')"
    work = tmp_path / "work"
    work.mkdir()
    process = container.start(
        lambda _: [sys.executable, "-c", script], env=dict(os.environ), workdir=work
    )
    assert process.stdin is not None and process.stdout is not None
    process.stdin.close()
    assert process.stdout.read().decode() == str(container.data / "tessdata")
    process.stdout.close()
    assert process.wait() == 0
    container.close()


@posix_only
def test_language_packs_of_a_run_win_over_the_copy(
    api: FakeApi, language_data: Path, tmp_path: Path
) -> None:
    container = Container(api, containment.APPCONTAINER, tmp_path)
    container.copy_language_data(language_data)
    work = tmp_path / "work"
    work.mkdir()
    process = container.start(
        lambda _: [sys.executable, "-c", "import os; print(os.environ['TESSDATA_PREFIX'], end='')"],
        env={**os.environ, "TESSDATA_PREFIX": str(work / "tessdata")},
        workdir=work,
    )
    assert process.stdin is not None and process.stdout is not None
    process.stdin.close()
    assert process.stdout.read().decode() == str(work / "tessdata")
    process.stdout.close()
    assert process.wait() == 0
    container.close()


@pytest.mark.usefixtures("language_data")
def test_refused_grants_are_shown(api: FakeApi) -> None:
    api.fail = {"grant"}
    passed = containment.select(lambda: api, lambda _: "")
    assert passed.container is not None and passed.note.startswith("self-test passed; not granted")
    passed.container.close()
    failed = containment.select(lambda: api, lambda _: "languages: deu")
    assert "grant failed with 0x00000005" in failed.note and "languages: deu" in failed.note


def test_places_that_are_never_granted(
    frozen: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert containment.runtime_targets(False) == [frozen[0]]
    monkeypatch.setattr(Path, "home", lambda: frozen[0] / "home")  # inside a target
    assert containment.runtime_targets(False) is None
    monkeypatch.setattr(Path, "home", lambda: frozen[0])
    assert containment.runtime_targets(False) is None
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal"))  # an installed folder
    assert containment.runtime_targets(False) is None
    monkeypatch.setattr(sys, "_MEIPASS", str(frozen[0]))
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: Path("\\\\server\\x"))
    assert containment.runtime_targets(False) is None


def test_the_choice_is_made_once(monkeypatch: pytest.MonkeyPatch, container: Container) -> None:
    choices = iter([Selection(container, "self-test passed")])
    monkeypatch.setattr(containment, "select", lambda: next(choices))
    assert containment.active() is container
    assert containment.active() is container
    containment.close()
    assert not container.journal.exists()


def test_giving_up_removes_the_grants(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, container: Container, tmp_path: Path
) -> None:
    monkeypatch.setattr(containment, "_selection", Selection(container, ""))
    container.grant_runtime(tmp_path)
    containment.launch_failed(container, ContainerError("CreateProcessW", 2))
    assert not api.acls and not container.journal.exists()
    with pytest.raises(ContainerError, match="given up"):
        container.start(lambda _: [sys.executable], env={}, workdir=tmp_path)
    containment.launch_failed(container, ContainerError("other", 2))  # a second thread
    assert containment.active() is None and "CreateProcessW" in containment.selection().note
    assert api.freed == 1


def test_giving_up_an_old_container_keeps_the_current_one(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, container: Container, tmp_path: Path
) -> None:
    current = Container(api, containment.APPCONTAINER, tmp_path)
    monkeypatch.setattr(containment, "_selection", Selection(current, ""))
    containment.launch_failed(container, ContainerError("CreateProcessW", 2))
    assert containment.active() is current and current.journal.exists()
    assert not container.journal.exists()


@pytest.mark.usefixtures("frozen")
def test_grants_that_stay_are_tried_again_at_exit(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, container: Container
) -> None:
    api.fail = {"revoke", "delete_profile"}
    assert containment.select(lambda: api, lambda _: "ocr: broken").container is None
    monkeypatch.setattr(containment, "_selection", Selection(container, ""))
    for _ in range(2):
        containment.launch_failed(container, ContainerError("CreateProcessW", 2))
    assert len(containment._retired) == 2 and api.acls and container.journal.exists()
    api.fail = set()
    containment.close()
    assert not api.acls and not api.profiles and not container.journal.exists()


SLEEP = "import time; time.sleep(60)"


@posix_only
def test_running_documents_finish_before_the_grants_go(
    api: FakeApi, container: Container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, container)
    runtime, work = tmp_path / "runtime", tmp_path / "work"
    runtime.mkdir()
    work.mkdir()
    container.grant_runtime(runtime)
    waiting = "import sys; sys.stdin.read()"
    seen: list[bool] = []
    with tempfile.TemporaryFile() as log:

        def start(script: str, output: Any) -> ContainedProcess:
            command = [sys.executable, "-c", script]
            return container.start(
                lambda _: command, env=dict(os.environ), workdir=work, output=output
            )

        idle = start(waiting, None)
        worker_process = start(SLEEP, log)
        failing = threading.Thread(
            target=containment.launch_failed, args=(container, ContainerError("launch", 5))
        )
        asking = threading.Thread(
            target=lambda: seen.append(containment.active() is None and runtime not in api.acls)
        )
        failing.start()
        while not container._retired:
            time.sleep(0.01)
        asking.start()
        asking.join(0.3)
        assert asking.is_alive() and not seen  # nobody may start at Low integrity yet
        assert runtime in api.acls and idle.poll() is None
        worker_process.kill()  # the document ends
        failing.join(20)
        asking.join(20)
    assert seen == [True]
    assert idle.poll() is not None  # a service would not end by itself
    for stream in (idle.stdin, idle.stdout):
        assert stream is not None
        stream.close()


@posix_only
def test_waiting_for_documents_is_bounded(
    api: FakeApi, container: Container, tmp_path: Path
) -> None:
    with tempfile.TemporaryFile() as log:
        process = container.start(
            lambda _: [sys.executable, "-c", SLEEP], env={}, workdir=tmp_path, output=log
        )
        assert container.retire(0.1)
        assert process.poll() is None  # it may still manage to finish
        process.kill()
        process.wait()


def test_a_child_that_cannot_be_waited_for_does_not_block(container: Container) -> None:
    class Broken(StuckApi):
        def wait(self, process: int, milliseconds: int) -> int | None:
            raise ContainerError("WaitForSingleObject", 6)

    container._workers.append(ContainedProcess(Broken(), 1, 4242))
    assert not container._busy()


@pytest.mark.usefixtures("frozen")
def test_a_failed_launch_during_the_self_test_does_not_hang(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The self-test starts the PDF service while selection() holds its lock."""

    def check(container: Container) -> str:
        containment.launch_failed(container, ContainerError("CreateProcessW", 5))
        return "the PDF service reports low integrity"

    select = containment.select
    monkeypatch.setattr(containment, "select", lambda: select(lambda: api, check))
    chosen = containment.selection()
    assert chosen.container is None and "PDF service" in chosen.note
    assert not api.acls and api.freed == 1


# --- another copy of the application ------------------------------------------------------------
def test_lockout_names_the_other_copy(
    api: FakeApi, container: Container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    (tmp_path / "searchify-pdf-container-broken.json").write_text("{")
    container.grant_runtime(tmp_path)
    assert containment.lockout() == ""  # not Windows
    monkeypatch.setattr(containment.platform, "system", lambda: "Windows")
    assert containment.lockout() == ""  # a folder of its own
    container.grant_runtime(Path(sys.prefix).resolve())
    assert f"(process {os.getpid()})" in containment.lockout()


def test_failures_explain_a_lockout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(containment, "lockout", lambda: "another copy")
    engine = OcrmypdfEngine(command=lambda: [sys.executable, "-c", "raise SystemExit(1)"])
    result = engine.run(request(tmp_path), threading.Event())
    assert result.reason is Reason.ENGINE_FAILED and "another copy" in result.detail
    service = PdfService(command=lambda: [sys.executable, "-c", ""], container=lambda: None)
    with pytest.raises(ServiceError, match="another copy") as info:
        service.layer()
    assert info.value.reason is Reason.ENGINE_FAILED  # the document isn't damaged
    service.close()


# --- cleaning up after a crash ----------------------------------------------------------------
def abandoned(api: FakeApi, folder: Path, **changes: Any) -> Path:
    target = folder / "app.exe"
    target.touch()
    left = Container(api, containment.APPCONTAINER, folder)
    left.grant_runtime(target)
    content = {**json.loads(left.journal.read_text()), "started": 0.0, **changes}
    left.journal.write_text(json.dumps(content))
    return left.journal


def test_sweep_undoes_a_crashed_run(api: FakeApi, tmp_path: Path) -> None:
    journal = abandoned(api, tmp_path)  # our pid, but started at another time: reused
    gone = json.loads(journal.read_text())
    journal.write_text(json.dumps({**gone, "targets": [*gone["targets"], str(tmp_path / "x")]}))
    data = tmp_path / f"searchify-pdf-data-{gone['name']}"
    data.mkdir()
    (data / "eng.traineddata").touch()
    containment.sweep(api, tmp_path)
    assert not api.acls and not api.profiles and not journal.exists() and api.freed == 1
    assert not data.exists()


def test_sweep_leaves_running_instances_alone(api: FakeApi, tmp_path: Path) -> None:
    journal = abandoned(api, tmp_path, started=psutil.Process().create_time())
    containment.sweep(api, tmp_path)
    assert journal.exists() and api.acls and api.profiles


def test_running(monkeypatch: pytest.MonkeyPatch) -> None:
    def raising(error: Exception) -> Callable[[int], Any]:
        def process(pid: int) -> Any:
            raise error

        return process

    monkeypatch.setattr(containment.psutil, "Process", raising(psutil.NoSuchProcess(4242)))
    assert containment._running(4242, 0.0) is False
    monkeypatch.setattr(containment.psutil, "Process", raising(psutil.AccessDenied(4242)))
    assert containment._running(4242, 0.0) is True


@pytest.mark.parametrize("call", ["revoke", "delete_profile", "derive_sid"])
def test_what_cannot_be_undone_is_tried_again(api: FakeApi, tmp_path: Path, call: str) -> None:
    journal = abandoned(api, tmp_path)
    api.fail = {call}
    containment.sweep(api, tmp_path)
    assert journal.exists()
    api.fail = set()
    containment.sweep(api, tmp_path)
    assert not journal.exists() and not api.acls and not api.profiles


@pytest.mark.parametrize(
    "content",
    ["{", "[]", "{}", '{"name": "Other.App", "targets": [], "pid": 4242, "started": 0}'],
)
def test_sweep_ignores_foreign_journals(api: FakeApi, tmp_path: Path, content: str) -> None:
    journal = tmp_path / "searchify-pdf-container-x.json"
    journal.write_text(content)
    containment.sweep(api, tmp_path)
    assert journal.exists() and api.freed == 0


def test_close_keeps_the_journal_when_something_is_left(api: FakeApi, tmp_path: Path) -> None:
    container = Container(api, containment.APPCONTAINER, tmp_path)
    api.fail = {"delete_profile"}
    container.close()
    assert container.journal.exists()


# --- starting children ------------------------------------------------------------------------
@posix_only
def test_children_get_pipes_and_only_their_work_folder(
    api: FakeApi, container: Container, tmp_path: Path
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1]); sys.exit(7)"
    process = container.start(
        lambda _: [sys.executable, "-c", script], env=dict(os.environ), workdir=work
    )
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(b"abc")
    process.stdin.close()
    assert process.stdout.read() == b"cba"
    process.stdout.close()
    assert process.wait() == 7 == process.poll() == process.returncode
    process.kill()  # already ended: nothing happens
    assert api.acls == {work: MODIFY}
    assert api.launches[0]["env"][sandbox.CONTAINER_ENV] == "appcontainer"
    assert api.launches[0]["lpac"] is False
    assert not api.open  # every duplicate was closed again


@posix_only
@pytest.mark.parametrize("piped", [True, False])
@pytest.mark.parametrize("call", ["inheritable", "launch"])
def test_a_failed_launch_leaks_nothing(
    api: FakeApi, container: Container, tmp_path: Path, call: str, piped: bool
) -> None:
    api.fail = {call}
    process = psutil.Process()
    with tempfile.TemporaryFile() as log:
        before = process.num_fds()
        with pytest.raises(ContainerError):
            container.start(
                lambda _: [sys.executable],
                env={},
                workdir=tmp_path,
                output=None if piped else log,
            )
        assert process.num_fds() == before
    assert not api.open


def test_a_grant_that_stays_does_not_hide_the_failed_launch(
    api: FakeApi, container: Container, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", "searchify_pdf")
    api.fail = {"launch", "revoke"}
    with pytest.raises(ContainerError, match="launch failed"):
        container.start(lambda _: [sys.executable], env={}, workdir=tmp_path)
    assert "work folder: revoke failed" in caplog.text


class StuckApi(FakeApi):
    def __init__(self) -> None:
        super().__init__()
        self.killed = threading.Event()
        self.waits: set[int] = set()

    def wait(self, process: int, milliseconds: int) -> int | None:
        self.waits.add(milliseconds)
        return 1 if self.killed.wait(milliseconds / 1000) else None

    def terminate(self, process: int) -> None:
        self.killed.set()


def test_waiting_times_out_and_allows_a_kill() -> None:
    api = StuckApi()
    process = ContainedProcess(api, 1, 4242)
    assert process.poll() is None
    with pytest.raises(subprocess.TimeoutExpired):
        process.wait(0.01)
    timer = threading.Timer(0.1, process.kill)
    timer.start()
    assert process.wait() == 1
    timer.join()
    assert api.waits == {0}  # never blocks while it holds the lock that a kill needs


# --- the engine and the service use it -----------------------------------------------------------
def use(monkeypatch: pytest.MonkeyPatch, container: Container) -> None:
    monkeypatch.setattr(containment, "_selection", Selection(container, ""))


def request(tmp_path: Path) -> EngineRequest:
    source = tmp_path / "in.pdf"
    if not source.exists():
        source.write_bytes(b"source bytes")
    return EngineRequest(source, tmp_path / "out.pdf", ("eng",), OcrMode.PRESERVE_TEXT)


COPY = """
import json, os, sys
request = json.loads(sys.argv[1])
source, output = request["handles"]
data = os.read(source, 100)
os.write(output, data.upper())
"""


@posix_only
def test_the_worker_gets_open_files(
    api: FakeApi, container: Container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, container)
    engine = OcrmypdfEngine(command=lambda: [sys.executable, "-c", COPY])
    result = engine.run(request(tmp_path), threading.Event())
    assert result.ok, result.detail
    assert (tmp_path / "out.pdf").read_bytes() == b"SOURCE BYTES"
    assert not {tmp_path, tmp_path / "in.pdf", tmp_path / "out.pdf"} & set(api.acls)


@posix_only
def test_a_failed_document_is_not_retried_with_less_protection(
    api: FakeApi, container: Container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, container)
    engine = OcrmypdfEngine(command=lambda: [sys.executable, "-c", "raise SystemExit(15)"])
    assert engine.run(request(tmp_path), threading.Event()).reason is Reason.ENGINE_FAILED
    assert len(api.launches) == 1 and containment.active() is container


@posix_only
def test_children_start_from_the_copy(
    api: FakeApi, container: Container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "app.sh"
    program.write_text('#!/bin/sh\necho "$0 $1 $_PYI_ARCHIVE_FILE"\n')
    container.copy_executable(program)
    assert container.executable is not None
    container.executable.chmod(0o700)
    process = container.start(lambda _: [str(program), "arg"], env={}, workdir=tmp_path)
    assert process.stdin is not None and process.stdout is not None
    process.stdin.close()
    said = process.stdout.read().decode().split()
    process.stdout.close()
    assert process.wait() == 0
    assert said == [str(container.executable), "arg", str(container.executable)]


def test_the_log_shows_each_workers_layer(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", "searchify_pdf")
    for script in ("print('sandbox: x (writes)')", ""):
        engine = OcrmypdfEngine(command=lambda script=script: [sys.executable, "-c", script])
        assert engine.run(request(tmp_path), threading.Event()).ok
    ends = [text.split(" ", 3)[3] for text in caplog.messages if "ended" in text]
    assert ends == ["ended with 0: sandbox: x (writes)", "ended with 0: sandbox: not reported"]
    assert "in.pdf" not in caplog.text


def test_showing_the_log(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    logger = logging.getLogger("searchify_pdf")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "level", logger.level)
    cli.show_log("")
    assert not logger.handlers
    cli.show_log("info")
    logger.info("shown")
    logger.debug("hidden")
    assert capsys.readouterr().err.endswith(" ms shown\n")


def test_a_failed_launch_uses_the_other_layer(
    api: FakeApi, container: Container, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, container)
    api.fail = {"launch"}
    plain = "import sys; sys.exit('handles' in sys.argv[1])"
    engine = OcrmypdfEngine(command=lambda: [sys.executable, "-c", plain])
    assert engine.run(request(tmp_path), threading.Event()).ok
    assert containment.active() is None


@pytest.mark.parametrize("call", ["inheritable", "launch"])
def test_the_other_layer_gets_a_work_folder_without_a_grant(
    api: FakeApi,
    container: Container,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    call: str,
) -> None:
    """The next child uses the same work folder; a grant on it locks Low integrity out."""
    api.fail = {call}
    granted: list[dict[Path, int]] = []
    popen = subprocess.Popen

    def start(*args: Any, **kwargs: Any) -> Any:
        granted.append(api.acls)
        return popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", start)
    use(monkeypatch, container)
    engine = OcrmypdfEngine(command=lambda: [sys.executable, "-c", ""])
    assert engine.run(request(tmp_path), threading.Event()).ok
    fresh = Container(api, containment.APPCONTAINER, tmp_path)
    service = PdfService(lambda: [sys.executable, "-c", SERVICE], container=lambda: fresh)
    try:
        assert service.layer() == "fake"
    finally:
        service.close()
    assert granted == [{}, {}]


@pytest.mark.parametrize(
    ("name", "error", "reason"),
    [
        ("in.pdf", FileNotFoundError("gone"), Reason.NOT_FOUND),
        ("in.pdf", PermissionError("locked"), Reason.UNREADABLE),
        ("out.pdf", PermissionError("read-only"), Reason.PERMISSION_DENIED),
    ],
)
def test_files_that_cannot_be_opened(
    api: FakeApi,
    container: Container,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    error: OSError,
    reason: Reason,
) -> None:
    use(monkeypatch, container)
    wanted = request(tmp_path)
    really_open = Path.open

    def refuse(self: Path, *args: Any, **kw: Any) -> Any:
        if self.name == name:
            raise error
        return really_open(self, *args, **kw)

    monkeypatch.setattr(Path, "open", refuse)
    result = OcrmypdfEngine().run(wanted, threading.Event())
    assert result.reason is reason and str(error) in result.detail
    assert not api.launches and containment.active() is container


SERVICE = """
import json, struct, sys
while size := sys.stdin.buffer.read(4):
    sys.stdin.buffer.read(struct.unpack(">I", size)[0])
    data = json.dumps({"ok": True, "result": {"value": "fake"}, "blobs": 0}).encode()
    sys.stdout.buffer.write(struct.pack(">I", len(data)) + data)
    sys.stdout.buffer.flush()
"""


@posix_only
def test_the_service_follows_the_layer(api: FakeApi, container: Container, tmp_path: Path) -> None:
    """One started in another layer is replaced: it can't read the runtime any more."""
    layer: list[Container | None] = [None]
    service = PdfService(lambda: [sys.executable, "-c", SERVICE], container=lambda: layer[0])
    try:
        assert service.layer() == "fake" and not api.launches
        plain = service._process
        assert service.layer() == "fake" and service._process is plain
        layer[0] = container
        assert service.layer() == "fake" and len(api.launches) == 1
        assert plain is not None and plain.poll() is not None
        layer[0] = Container(api, containment.APPCONTAINER, tmp_path)
        assert service.layer() == "fake" and len(api.launches) == 2
        layer[0].close()
    finally:
        service.close()


@posix_only
def test_a_container_given_up_between_check_and_request(
    api: FakeApi, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, container)
    service = PdfService(lambda: [sys.executable, "-c", SERVICE])
    try:
        service.layer()
        real, calls = containment.active, iter([container])
        service._container = lambda: next(calls, None) or real()
        container._retired = True  # another thread is just giving it up
        assert service.layer() == "fake"
        assert containment.active() is None and service._started_in is None
        assert not container.journal.exists()
    finally:
        service.close()


@posix_only
def test_the_service_runs_in_the_container(api: FakeApi, container: Container) -> None:
    service = PdfService(container=lambda: container)
    try:
        assert service.layer().startswith("sandbox: ")
        assert len(api.launches) == 1
    finally:
        service.close()


def test_the_service_falls_back_when_it_cannot_be_launched(
    api: FakeApi, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, container)
    api.fail = {"launch"}
    service = PdfService(container=lambda: container)
    try:
        assert service.layer().startswith("sandbox: ")
        assert not api.launches and containment.active() is None
    finally:
        service.close()


# --- inside the child ----------------------------------------------------------------------------
def test_report_comes_from_the_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox.platform, "system", lambda: "Windows")
    monkeypatch.setattr(sandbox, "_low_integrity", lambda d, f: True)
    monkeypatch.setenv(sandbox.CONTAINER_ENV, "lpac")
    monkeypatch.setattr(sandbox, "_in_app_container", lambda: False)
    assert sandbox.apply([tmp_path]).describe() == "sandbox: low integrity (writes)"
    monkeypatch.setattr(sandbox, "_in_app_container", lambda: True)
    report = sandbox.apply([tmp_path])
    assert report.active and report.describe() == "sandbox: lpac (writes, reads, network)"
    monkeypatch.delenv(sandbox.CONTAINER_ENV)
    assert sandbox.apply([tmp_path]).container == "appcontainer"


def keep_path_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have the methods ``adapt_to_container`` replaces put back after the test."""
    for name in ("exists", "is_dir", "is_file"):
        monkeypatch.setattr(Path, name, getattr(Path, name))


def test_adapting_to_the_container(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    keep_path_checks(monkeypatch)
    modes: list[tuple[int, int | None]] = []
    monkeypatch.setattr(
        os, "mkdir", lambda path, mode=0o777, *, dir_fd=None: modes.append((mode, dir_fd))
    )
    monkeypatch.setattr(subprocess.Popen, "_get_devnull", subprocess.Popen._get_devnull)  # type: ignore[attr-defined]
    original = subprocess.Popen._get_devnull  # type: ignore[attr-defined]
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("TEMP", "elsewhere")
    monkeypatch.setenv("TMP", "elsewhere")
    sandbox.adapt_to_container()
    assert os.environ["TEMP"] == os.environ["TMP"] == str(tmp_path)
    os.mkdir("a", 0o700)
    os.mkdir("b", 0o750)
    os.mkdir("c")
    assert modes == [(0o777, None), (0o750, None), (0o777, None)]

    def refuse(*_: Any, **__: Any) -> os.stat_result:
        raise PermissionError(13, "Access is denied")

    with monkeypatch.context() as patched:
        patched.setattr(os, "stat", refuse)
        assert not (tmp_path.exists() or tmp_path.is_dir() or tmp_path.is_file())
    assert tmp_path.is_dir() and not tmp_path.is_file()
    assert subprocess.Popen._get_devnull is original  # type: ignore[attr-defined]  # it opens


def test_a_closed_null_device_is_replaced_by_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    keep_path_checks(monkeypatch)
    monkeypatch.setattr(os, "mkdir", os.mkdir)
    monkeypatch.setattr(subprocess.Popen, "_get_devnull", subprocess.Popen._get_devnull)  # type: ignore[attr-defined]
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setenv("TEMP", "kept")

    def refuse(*_: Any, **__: Any) -> int:
        raise PermissionError("NUL")

    with monkeypatch.context() as patched:
        patched.setattr(os, "open", refuse)
        sandbox.adapt_to_container()
    assert os.environ["TEMP"] == "kept"
    duplicated: list[int] = []
    monkeypatch.setattr(os, "dup", lambda fd: duplicated.append(fd) or 77)
    process = SimpleNamespace()
    get = subprocess.Popen._get_devnull  # type: ignore[attr-defined]
    assert get(process) == get(process) == 77 and duplicated == [0]


def test_children_adapt_only_inside_a_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapted: list[int] = []
    monkeypatch.setattr(sandbox, "adapt_to_container", lambda: adapted.append(1))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    for layer, count in (("", 0), ("appcontainer", 2)):
        report = sandbox.SandboxReport(container=layer)
        monkeypatch.setattr(sandbox, "apply", lambda *_, report=report, **__: report)
        assert worker.confine() == pdf_service.confine() == report.describe()
        assert len(adapted) == count


def test_a_contained_child_does_not_look_for_the_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sandbox, "runtime_read_dirs", lambda: [tmp_path])
    monkeypatch.setattr(sandbox, "_in_app_container", lambda: False)
    assert sandbox.child_read_dirs() == [tmp_path]
    monkeypatch.setattr(sandbox, "_in_app_container", lambda: True)
    assert sandbox.child_read_dirs() == []


def test_a_refused_folder_is_not_part_of_the_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused, stat = tmp_path / "_temp", os.stat
    refused.mkdir()
    monkeypatch.setattr(sys, "path", [str(refused)])
    home = Path("/nonexistent-home")
    assert refused.resolve() in sandbox.runtime_read_dirs({}, home)

    def refuse(path: Any, **kw: Any) -> os.stat_result:
        if os.fspath(path).endswith("_temp"):
            raise PermissionError(13, "Access is denied")
        return stat(path, **kw)

    monkeypatch.setattr(os, "stat", refuse)
    monkeypatch.setattr(os.path, "isdir", genericpath.isdir)  # nt has its own, in C
    assert refused.resolve() not in sandbox.runtime_read_dirs({}, home)


def test_inherited_windows_handles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "f"
    file.write_bytes(b"data")
    opened: list[tuple[int, int]] = []

    def open_osfhandle(handle: int, flags: int) -> int:
        opened.append((handle, flags))
        return os.open(file, os.O_RDWR)

    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(open_osfhandle=open_osfhandle))
    monkeypatch.setattr(worker, "os", SimpleNamespace(**{**vars(os), "name": "nt"}))
    monkeypatch.setattr(worker.os, "O_BINARY", 0x8000, raising=False)
    with worker.open_inherited(500, "rb") as stream:
        assert stream.read() == b"data"
    with worker.open_inherited(504, "w+b") as stream:
        stream.write(b"new")
    assert file.read_bytes()[:3] == b"new"
    assert opened == [(500, os.O_RDONLY | 0x8000), (504, os.O_RDWR | 0x8000)]


@posix_only
@pytest.mark.ocr
def test_real_ocr_through_open_files_only(tmp_path: Path) -> None:
    """The worker converts a document it has no path for (all platforms' sandbox on)."""
    source = synthetic.scanned_pdf(tmp_path / "in.pdf")
    work = tmp_path / "work"
    work.mkdir()
    with source.open("rb") as inp, (tmp_path / "out.pdf").open("w+b") as out:
        wanted = {
            "source": "not-given.pdf",
            "output": "not-given-either.pdf",
            "languages": ["eng"],
            "mode": "preserve_text",
            "handles": [inp.fileno(), out.fileno()],
        }
        subprocess.run(
            [sys.executable, "-m", "searchify_pdf.engines.worker", json.dumps(wanted)],
            pass_fds=(inp.fileno(), out.fileno()),
            env={**os.environ, "TMPDIR": str(work)},
            timeout=120,
            check=True,
        )
    words = ["Searchable", "invoice", "Payment", "thirty"]
    assert contains_words(all_text(tmp_path / "out.pdf"), words)


# --- the self-test -------------------------------------------------------------------------------
GOOD = {
    **dict.fromkeys(preflight.NEEDED, "ok"),
    "read other file": "PermissionError: x",
    "write other file": "PermissionError: x",
}
LAYER = "sandbox: appcontainer (writes, reads, network)"


@pytest.mark.parametrize(
    ("report", "complaint"),
    [
        (Report(LAYER, GOOD), ""),
        (Report("sandbox: low integrity (writes)", GOOD), "the worker reports"),
        (Report(LAYER, {**GOOD, "ocr": "OSError: x"}), "ocr: OSError: x"),
        (Report(LAYER, {k: v for k, v in GOOD.items() if k != "ocr"}), "ocr: not reached"),
        (Report(LAYER, {**GOOD, "read other file": "ok"}), "read other file was not refused: ok"),
        (Report(LAYER, {**GOOD, "write other file": "FileNotFoundError: x"}), "was not refused"),
    ],
)
def test_judging_the_self_test(report: Report, complaint: str) -> None:
    trouble = preflight.judge(report, "appcontainer")
    assert complaint in trouble and bool(trouble) is bool(complaint)


def test_a_child_that_unpacked_itself_again_is_noticed(monkeypatch: pytest.MonkeyPatch) -> None:
    preflight._runtime_folder(None)
    monkeypatch.setattr(sys, "_MEIPASS", "/tmp/_MEI2", raising=False)
    preflight._runtime_folder("/tmp/_MEI2")
    with pytest.raises(RuntimeError, match="_MEI2, not from /tmp/_MEI1"):
        preflight._runtime_folder("/tmp/_MEI1")


def test_parsing_ignores_other_output() -> None:
    text = 'noise\npreflight ["layer", "sandbox: x"]\npreflight {bad\npreflight ["ocr", "ok"]\n'
    report = preflight.parse(text)
    assert (report.layer, report.steps) == ("sandbox: x", {"ocr": "ok"})
    assert preflight.parse("").layer == "sandbox: unknown"


def test_a_witness_notices_visitors() -> None:
    with preflight.Witness() as witness:
        assert witness.visited() is False  # its own control connection doesn't count
        socket.create_connection(witness.address, 5).close()
        assert witness.visited() is True
        assert witness.visited() is False


def test_a_witness_needs_its_control(monkeypatch: pytest.MonkeyPatch) -> None:
    class Stranger:
        def __init__(self, *_: Any) -> None: ...
        def getsockname(self) -> tuple[str, int]:
            return ("127.0.0.1", 1)

        def __enter__(self) -> Stranger:
            return self

        def __exit__(self, *_: object) -> None: ...

    connect = socket.create_connection

    def other(address: tuple[str, int], timeout: float) -> Stranger:
        connect(address, timeout).close()
        return Stranger()

    monkeypatch.setattr(socket, "create_connection", other)
    with pytest.raises(OSError, match="control"):
        preflight.Witness()


@pytest.mark.ocr
def test_every_language_is_really_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What the container did on Windows: English is there, the other language isn't."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    preflight._languages(["eng", "deu"])
    with pytest.raises(RuntimeError, match=r"^xyz \(exit code \d+\)") as info:
        preflight._languages(["eng", "xyz"])
    assert "eng (exit" not in str(info.value)
    with pytest.raises(RuntimeError, match="no languages"):
        preflight._languages([])


@pytest.mark.ocr
def test_a_missing_language_speaks_against_the_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    offered = OcrmypdfEngine().available_languages()
    assert {"eng", "deu"} <= set(offered)
    monkeypatch.setattr(OcrmypdfEngine, "available_languages", lambda _: ("eng", "equ", "zzz"))
    report = preflight.probe(None)
    assert report.steps["languages"].startswith("RuntimeError: zzz")
    assert "equ" not in report.steps["languages"] and report.steps["parsers"] == "ok"
    assert "languages: RuntimeError: zzz" in preflight.judge(report, "appcontainer")


@pytest.mark.ocr
def test_the_real_self_test_passes_here(tmp_path: Path) -> None:
    with preflight.Witness() as witness:
        host, port = witness.address
        report = preflight.probe(None, [witness.address])
        visited = witness.visited()
    assert {step: report.steps[step] for step in preflight.NEEDED} == dict.fromkeys(
        preflight.NEEDED, "ok"
    ), report.output
    if "network" in report.layer:
        assert report.steps[f"connect {host}:{port}"].startswith("PermissionError")
    assert visited is (report.steps[f"connect {host}:{port}"] == "ok")
    if "reads" in report.layer:
        assert report.steps["read other file"].startswith("PermissionError")
    if report.layer != "sandbox: not available":
        assert report.steps["write other file"].startswith("PermissionError")


@pytest.mark.ocr
def test_self_test_steps_report_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import ocrmypdf

    monkeypatch.setattr(ocrmypdf, "ocr", lambda **_: 15)
    monkeypatch.setattr(preflight, "_tesseract", lambda: None)
    monkeypatch.setattr(worker, "confine", lambda: "sandbox: test")  # never pytest itself
    canary = tmp_path / "private.txt"
    canary.write_text("x")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        address = list(listener.getsockname())
        body = {"preflight": {"canary": str(canary), "connect": [address], "languages": ["eng"]}}
        assert worker.main([json.dumps(body)]) == 0
    report = preflight.parse(capsys.readouterr().out)
    assert report.layer == "sandbox: test"
    assert report.steps["ocr"] == "RuntimeError: exit code 15"
    assert report.steps["read other file"] == "ok"  # and that is why judge() refuses it
    assert report.steps[f"connect {address[0]}:{address[1]}"] == "ok"


def test_a_hanging_self_test_is_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    from searchify_pdf.engines import ocrmypdf_engine

    hang = [sys.executable, "-c", "import time; time.sleep(60)"]
    monkeypatch.setattr(ocrmypdf_engine, "worker_command", lambda: hang)
    monkeypatch.setattr(containment, "PREFLIGHT_TIMEOUT_SECONDS", 0.3)
    assert preflight.probe(None).output.endswith("timed out")


def test_the_self_test_goes_on_after_a_failed_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import ocrmypdf

    def broken() -> str:
        raise PermissionError(13, "Zugriff verweigert: D:\\Büro")

    def ocr(**kwargs: Any) -> int:
        assert isinstance(kwargs["output_file"], io.IOBase)  # what OCRmyPDF insists on
        kwargs["output_file"].write(b"%PDF")
        return 0

    monkeypatch.setattr(ocrmypdf, "ocr", ocr)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    canary = tmp_path / "private.txt"
    canary.write_text("x")
    assert preflight.run({"canary": str(canary), "languages": ["eng"]}, broken) == 0
    output = capsys.readouterr().out
    assert output.isascii() and "Traceback" in output and "in broken" in output
    report = preflight.parse(output)
    assert report.layer == "sandbox: setup failed"
    assert report.steps["sandbox setup"].startswith("PermissionError")
    assert set(report.steps) > set(preflight.NEEDED)
    trouble = preflight.judge(report, "appcontainer")
    assert "setup failed" in trouble and "Traceback" in trouble


@posix_only
def test_self_test_of_both_children(
    api: FakeApi, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    trouble = containment._preflight(container)  # nothing confines them
    assert "the worker reports" in trouble and "the PDF service reports" in trouble
    assert trouble.rstrip().splitlines()[-1].startswith("sandbox: ")  # the service's stderr
    assert len(api.launches) == 2
    monkeypatch.setattr(preflight, "probe", lambda _: Report(LAYER, GOOD))
    assert "the PDF service reports" in preflight.problem(container)
    monkeypatch.setattr(PdfService, "layer", lambda _: LAYER)
    assert preflight.problem(container) == ""

    def broken(_: PdfService) -> str:
        raise ServiceError(Reason.TIMEOUT, "slow")

    monkeypatch.setattr(PdfService, "layer", broken)
    assert "PDF service: timeout: slow" in preflight.problem(container)


# --- --sandbox-status ----------------------------------------------------------------------------
@pytest.mark.ocr
def test_sandbox_status_of_this_machine() -> None:
    out = io.StringIO()
    assert cli.main(["--sandbox-status"], stdout=out) == cli.EXIT_OK, out.getvalue()
    lines = out.getvalue().splitlines()
    assert lines[0].startswith("OCR worker: sandbox: ")
    assert lines[1].startswith("PDF service: sandbox: ")
    assert "  languages: ok" in lines and "  ocr: ok" in lines
    assert "  control connection from the application: ok" in lines
    if "network" in lines[0]:
        assert "  connection from the worker: none arrived" in lines


def test_sandbox_status_reports_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_: PdfService) -> str:
        raise ServiceError(Reason.TIMEOUT, "slow")

    monkeypatch.setattr(PdfService, "layer", broken)
    note = "container unavailable: x \ufffd"
    monkeypatch.setattr(containment, "_selection", Selection(None, note))
    steps = {**GOOD, "ocr": "OSError: \U0001f4c4"}
    monkeypatch.setattr(preflight, "probe", lambda *_: Report(LAYER, steps, "raw\ufffd log"))
    out = io.StringIO()
    assert cli.sandbox_status(UiLanguage.GERMAN, out) == cli.EXIT_FAILED
    text = out.getvalue()
    assert "PDF-Dienst: timeout: slow" in text and "Grund: container unavailable: x" in text
    assert text.endswith("raw\\ufffd log\n")
    assert text.isascii()  # a Windows console may not know the characters


# --- real Windows ----------------------------------------------------------------------------------
@pytest.fixture
def real(monkeypatch: pytest.MonkeyPatch) -> Container:
    """A real container for this Python installation. Not getting one is a failure."""
    monkeypatch.setenv(sandbox.DISABLE_ENV, "appcontainer")
    chosen = containment.selection()
    assert chosen.container is not None, chosen.note
    return chosen.container


OUTSIDE = ("1.1.1.1", 443)


@windows_only
@pytest.mark.ocr
def test_real_container_refuses_files_and_network(real: Container) -> None:
    with preflight.Witness() as witness:  # connects from this process first
        local = witness.address
        report = preflight.probe(real, [local, OUTSIDE])
        assert not witness.visited()
    print(report.output)
    assert report.layer == "sandbox: appcontainer (writes, reads, network)"
    assert report.steps["read other file"].startswith("PermissionError")
    assert report.steps["write other file"].startswith("PermissionError")
    assert report.steps[f"connect {local[0]}:{local[1]}"] != "ok"
    try:
        socket.create_connection(OUTSIDE, 5).close()
    except OSError as exc:
        pytest.skip(f"no control: this machine can't reach {OUTSIDE} either: {exc}")
    assert report.steps[f"connect {OUTSIDE[0]}:{OUTSIDE[1]}"] != "ok"


@windows_only
@pytest.mark.ocr
def test_real_container_converts_a_document(real: Container, tmp_path: Path) -> None:
    source = synthetic.scanned_pdf(tmp_path / "in.pdf")
    languages = OcrmypdfEngine().available_languages()
    assert "deu" in languages  # not only what lies beside tesseract.exe
    wanted = EngineRequest(source, tmp_path / "out.pdf", languages, OcrMode.PRESERVE_TEXT)
    result = OcrmypdfEngine().run(wanted, threading.Event())
    assert result.ok, result.detail
    assert containment.active() is real  # it did not silently fall back
    words = ["Searchable", "invoice", "Payment", "thirty"]
    assert contains_words(all_text(tmp_path / "out.pdf"), words)


@windows_only
@pytest.mark.ocr
def test_real_container_serves_documents(real: Container, tmp_path: Path) -> None:
    pdf = synthetic.scanned_pdf(tmp_path / "in.pdf").read_bytes()
    service = PdfService(container=lambda: real)
    try:
        assert service.layer() == "sandbox: appcontainer (writes, reads, network)"
        assert service.call("count_pages", {"password": ""}, [pdf])[0] == {"value": 1}
    finally:
        service.close()
    assert containment.active() is real


@windows_only
@pytest.mark.ocr
def test_real_low_integrity_works_after_giving_up(real: Container, tmp_path: Path) -> None:
    """The grants lock Low integrity out, so they must be gone when it takes over."""
    from searchify_pdf.engines import pdf_inspect

    source = synthetic.scanned_pdf(tmp_path / "in.pdf")
    assert pdf_inspect.inspect_pdf(source).page_count == 1
    assert "appcontainer" in pdf_service.shared().layer()
    containment.launch_failed(real, ContainerError("CreateProcessW", 5))
    assert containment.active() is None and not real.journal.exists()
    wanted = EngineRequest(source, tmp_path / "out.pdf", ("eng",), OcrMode.PRESERVE_TEXT)
    result = OcrmypdfEngine().run(wanted, threading.Event())
    assert result.ok, result.detail
    assert pdf_service.shared().layer() == "sandbox: low integrity (writes)"
    assert contains_words(all_text(tmp_path / "out.pdf"), ["Searchable", "invoice", "Payment"])


@windows_only
@pytest.mark.ocr
def test_real_container_leaves_no_grants(real: Container) -> None:
    from searchify_pdf.engines import win32_container

    def permissions() -> str:
        done = subprocess.run(["icacls", sys.prefix], capture_output=True, text=True, check=True)
        return done.stdout

    package = "S-1-15-2-"  # container identities, unless Windows resolves the name
    during = permissions()
    assert package in during or real.name.lower() in during.lower(), during
    containment.close()
    after = permissions()
    assert package not in after and real.name.lower() not in after.lower(), after
    assert not real.journal.exists()
    assert win32_container.load().in_app_container() is False
