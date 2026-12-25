# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""OCR worker sandbox (#13, ADR 0016).

The pytest process itself is never sandboxed: the logic runs against a fake libc here,
and the real kernel restrictions are exercised in a child process.
"""

from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from searchify_pdf.engines import sandbox, worker
from searchify_pdf.engines.sandbox import SandboxReport


class FakeLibc:
    """Answers the Landlock syscalls and prctl like a kernel with ``abi`` would."""

    def __init__(self, abi: int = 4, fail: str = "") -> None:
        self.abi, self.fail = abi, fail
        self.calls: list[tuple[Any, ...]] = []
        # plain functions (not bound methods), so the code can set ``restype`` on them
        self.syscall = lambda *args: self._syscall(*args)
        self.prctl = lambda *args: self._prctl(*args)

    def _syscall(self, number: int, *args: Any) -> int:
        self.calls.append((number, *args))
        if number == sandbox._SYS_LANDLOCK_CREATE_RULESET:
            if args[2] == sandbox._CREATE_RULESET_VERSION:
                return self.abi
            if self.fail == "create":
                return -1
            self.attr = bytes(args[0].raw)
            return os.open(os.devnull, os.O_RDONLY)
        if number == sandbox._SYS_LANDLOCK_ADD_RULE:
            self.rules = [*getattr(self, "rules", []), struct.unpack("<Qi", args[2].raw)[0]]
            return -1 if self.fail == "rule" else 0
        return -1 if self.fail == "restrict" else 0

    def _prctl(self, option: int, *args: Any) -> int:
        self.calls.append(("prctl", option))
        if option == sandbox._PR_SET_NO_NEW_PRIVS:
            return -1 if self.fail == "nnp" else 0
        return -1 if self.fail == "seccomp" else 0


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "linux":  # the code opens rule paths with Linux-only O_PATH
        pytest.skip("Landlock rules need a Linux host")
    monkeypatch.delenv(sandbox.DISABLE_ENV, raising=False)
    monkeypatch.setattr(sandbox.platform, "system", lambda: "Linux")
    monkeypatch.setattr(sandbox.platform, "machine", lambda: "x86_64")


def use(monkeypatch: pytest.MonkeyPatch, libc: FakeLibc) -> FakeLibc:
    monkeypatch.setattr(sandbox, "_libc", lambda: libc)
    return libc


def test_rights_grow_with_the_abi() -> None:
    assert sandbox.write_rights(1) & sandbox.FS_REFER == 0
    assert sandbox.write_rights(2) & sandbox.FS_REFER
    assert sandbox.write_rights(2) & sandbox.FS_TRUNCATE == 0
    assert sandbox.write_rights(3) & sandbox.FS_TRUNCATE
    for abi in (1, 3):  # write rights never include reading or executing
        assert sandbox.write_rights(abi) & sandbox.READ_RIGHTS == 0


def test_seccomp_program_jumps_stay_inside_and_end_in_returns() -> None:
    program = sandbox.seccomp_program(0xC000003E, 41)
    instructions = [struct.unpack("<HBBI", program[i : i + 8]) for i in range(0, len(program), 8)]
    assert len(instructions) == 11
    for index, (code, jt, jf, _) in enumerate(instructions):
        if code in (sandbox._JEQ_K, sandbox._JGE_K):
            assert index + 1 + max(jt, jf) < len(instructions)
    assert instructions[-2] == (sandbox._RET_K, 0, 0, sandbox._RET_ALLOW)
    assert instructions[-1][3] == instructions[2][3] == sandbox._RET_ERRNO | sandbox._EACCES
    assert (sandbox._JEQ_K, 0, 2, 41) in instructions and (
        sandbox._JEQ_K,
        1,
        0,
        0xC000003E,
    ) in instructions


@pytest.mark.usefixtures("linux")
def test_full_sandbox_with_network_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    libc = use(monkeypatch, FakeLibc(abi=4))
    out = tmp_path / "out.pdf"
    out.touch()
    report = sandbox.apply([tmp_path], [out])
    assert report == SandboxReport(landlock_abi=4, landlock_network=True, seccomp=True)
    assert report.active
    assert struct.unpack("<QQ", libc.attr) == (
        sandbox.write_rights(4),
        sandbox.NET_BIND_TCP | sandbox.NET_CONNECT_TCP,
    )
    assert libc.rules == [
        sandbox.write_rights(4),
        sandbox.FS_WRITE_FILE | sandbox.FS_TRUNCATE,
    ]
    assert libc.calls[0] == ("prctl", sandbox._PR_SET_NO_NEW_PRIVS)  # before any restriction
    assert libc.calls[-1] == ("prctl", sandbox._PR_SET_SECCOMP)
    assert report.describe() == (
        "sandbox: landlock abi 4 (writes, network), seccomp (no network sockets)"
    )


@pytest.mark.usefixtures("linux")
def test_read_restriction_grants_only_named_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    libc = use(monkeypatch, FakeLibc(abi=3))
    out, source = tmp_path / "out.pdf", tmp_path / "in.pdf"
    out.touch()
    source.touch()
    report = sandbox.apply(
        [tmp_path],
        [out],
        readable_dirs=[tmp_path, tmp_path / "missing"],
        readable_files=[source, tmp_path / "gone.pdf"],
    )
    assert report == SandboxReport(landlock_abi=3, landlock_reads=True, seccomp=True)
    handled = sandbox.write_rights(3) | sandbox.READ_RIGHTS
    assert struct.unpack("<Q", libc.attr) == (handled,)
    file_write = sandbox.FS_WRITE_FILE | sandbox.FS_TRUNCATE | sandbox.FS_READ_FILE
    file_read = sandbox.FS_READ_FILE | sandbox.FS_EXECUTE
    # missing paths are skipped; the executable is granted as a file, never its folder
    assert libc.rules == [handled, file_write, sandbox.READ_RIGHTS, file_read, file_read]
    assert report.describe() == (
        "sandbox: landlock abi 3 (writes, reads), seccomp (no network sockets)"
    )


@pytest.mark.usefixtures("linux")
def test_allow_reads_keeps_the_rest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    libc = use(monkeypatch, FakeLibc(abi=4))
    monkeypatch.setenv(sandbox.DISABLE_ENV, "Allow-Reads")
    report = sandbox.apply([tmp_path], readable_dirs=[tmp_path], readable_files=[tmp_path])
    assert report == SandboxReport(landlock_abi=4, landlock_network=True, seccomp=True)
    assert struct.unpack("<QQ", libc.attr)[0] == sandbox.write_rights(4)
    assert libc.rules == [sandbox.write_rights(4)]


@pytest.mark.usefixtures("linux")
def test_read_restriction_is_not_reported_without_landlock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, FakeLibc(abi=0))
    report = sandbox.apply([tmp_path], readable_dirs=[tmp_path])
    assert report == SandboxReport(seccomp=True)


def test_runtime_read_dirs_never_include_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    tools = home / ".local" / "bin"
    prefix = tmp_path / "opt" / "brew"
    tessdata = tmp_path / "tessdata"
    for folder in (tools, prefix / "bin", tessdata):
        folder.mkdir(parents=True)
    monkeypatch.chdir(home)
    monkeypatch.setattr(sandbox.sys, "path", ["", str(home), str(tmp_path / "nowhere"), "rel"])
    env = {
        "PATH": os.pathsep.join([str(tools), str(prefix / "bin"), "relative", ""]),
        "TESSDATA_PREFIX": str(tessdata),
    }
    found = sandbox.runtime_read_dirs(env, home)
    assert tools.resolve() in found  # the folder itself, not ~/.local
    assert (home / ".local").resolve() not in found
    assert prefix.resolve() in found  # covers its bin folder (nested ones are dropped)
    assert (prefix / "bin").resolve() not in found
    assert tessdata.resolve() in found
    assert all(not (p == home.resolve() or p in home.resolve().parents) for p in found)
    assert tmp_path.resolve() not in found  # contains home
    assert len(found) == len(set(found))
    assert Path(sys.prefix).resolve() in found or Path(sys.prefix).resolve() in home.parents


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege there")
def test_a_link_that_points_to_itself_does_not_stop_every_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Python 3.12 raises RuntimeError when it resolves one."""
    (tmp_path / "loop").symlink_to(tmp_path / "loop")
    (tmp_path / "good" / "bin").mkdir(parents=True)
    loop = str(tmp_path / "loop")
    monkeypatch.setattr(sandbox.sys, "path", [loop, *sys.path])
    env = {
        "PATH": os.pathsep.join([loop, str(tmp_path / "good" / "bin")]),
        "TESSDATA_PREFIX": loop,
    }
    found = sandbox.runtime_read_dirs(env, Path("/nonexistent-home"))
    assert (tmp_path / "good").resolve() in found  # the entries after it still count
    assert tmp_path / "loop" not in found
    assert tmp_path.resolve() not in found  # nor the folder that holds the broken entry


def test_runtime_read_dirs_include_the_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sandbox.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert tmp_path.resolve() in sandbox.runtime_read_dirs({}, Path("/nonexistent-home"))
    assert sandbox.runtime_read_dirs(dict(os.environ)) == sandbox.runtime_read_dirs(None)


def test_runtime_read_dirs_cover_a_macos_bundle_but_not_the_folder_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frameworks = tmp_path / "Downloads" / "Searchify PDF.app" / "Contents" / "Frameworks"
    frameworks.mkdir(parents=True)
    monkeypatch.setattr(sandbox.sys, "_MEIPASS", str(frameworks), raising=False)
    found = sandbox.runtime_read_dirs({}, Path("/nonexistent-home"))
    assert frameworks.parent.resolve() in found  # Resources, linked from Frameworks
    assert (tmp_path / "Downloads").resolve() not in found
    plain = tmp_path / "Contents" / "bundle"
    plain.mkdir(parents=True)
    monkeypatch.setattr(sandbox.sys, "_MEIPASS", str(plain), raising=False)
    found = sandbox.runtime_read_dirs({}, Path("/nonexistent-home"))
    assert plain.resolve() in found and plain.parent.resolve() not in found


def test_frozen_app_does_not_open_the_download_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "home" / "Downloads"
    (downloads / "tools").mkdir(parents=True)
    binary = downloads / "tools" / "searchify-pdf"
    binary.write_bytes(b"")
    monkeypatch.setattr(sandbox.sys, "executable", str(binary))
    assert downloads.resolve() in sandbox.runtime_read_dirs({}, Path("/nonexistent-home"))
    monkeypatch.setattr(sandbox.sys, "frozen", True, raising=False)
    found = sandbox.runtime_read_dirs({}, Path("/nonexistent-home"))
    assert not any(p == downloads.resolve() or downloads.resolve() in p.parents for p in found)


@pytest.mark.usefixtures("linux")
def test_older_kernel_without_network_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    libc = use(monkeypatch, FakeLibc(abi=3))
    report = sandbox.apply([tmp_path])
    assert report == SandboxReport(landlock_abi=3, seccomp=True)
    assert struct.unpack("<Q", libc.attr) == (sandbox.write_rights(3),)
    assert report.describe() == "sandbox: landlock abi 3 (writes), seccomp (no network sockets)"


@pytest.mark.usefixtures("linux")
@pytest.mark.parametrize("fail", ["create", "rule", "restrict"])
def test_landlock_failures_keep_seccomp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: str
) -> None:
    use(monkeypatch, FakeLibc(abi=2, fail=fail))
    assert sandbox.apply([tmp_path]) == SandboxReport(seccomp=True)


@pytest.mark.usefixtures("linux")
def test_no_landlock_and_unknown_architecture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, FakeLibc(abi=-1))
    monkeypatch.setattr(sandbox.platform, "machine", lambda: "riscv64")
    report = sandbox.apply([tmp_path])
    assert report == SandboxReport() and not report.active
    assert report.describe() == "sandbox: not available"


@pytest.mark.usefixtures("linux")
@pytest.mark.parametrize("fail", ["nnp", "seccomp"])
def test_prctl_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: str) -> None:
    use(monkeypatch, FakeLibc(abi=1, fail=fail))
    expected = SandboxReport() if fail == "nnp" else SandboxReport(landlock_abi=1)
    assert sandbox.apply([tmp_path]) == expected


@pytest.mark.usefixtures("linux")
def test_missing_path_or_libc_never_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, FakeLibc(abi=2))
    assert sandbox.apply([tmp_path / "missing"]) == SandboxReport()

    def no_libc() -> ctypes.CDLL:
        raise OSError("no libc")

    monkeypatch.setattr(sandbox, "_libc", no_libc)
    assert sandbox.apply([tmp_path]) == SandboxReport()


@pytest.mark.parametrize("value", ["off", "OFF", "0", "false", "no"])
def test_can_be_disabled(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(sandbox.DISABLE_ENV, value)
    report = sandbox.apply([Path(".")])
    assert report.disabled and report.describe() == "sandbox: disabled"


def test_worker_confine_grants_temp_and_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[tuple[Any, ...]] = []

    def fake_apply(dirs: list[Path], files: list[Path], **reads: Any) -> SandboxReport:
        seen.append((dirs, files, reads))
        return SandboxReport(seccomp=True)

    monkeypatch.setattr(sandbox, "apply", fake_apply)
    monkeypatch.setattr(sandbox, "runtime_read_dirs", lambda: [tmp_path / "rt"])
    monkeypatch.setattr(worker.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    monkeypatch.setattr(worker, "_coverage_data_dirs", lambda: [tmp_path / "cov"])
    source = tmp_path / "in.pdf"
    (tmp_path / "t").mkdir()
    monkeypatch.chdir(tmp_path)  # restored afterwards; confine moves into the temp folder
    worker.confine(source)
    assert Path.cwd() == tmp_path / "t"
    assert seen == [
        (
            [tmp_path / "t", tmp_path / "cov"],
            [Path(os.devnull)],  # the output is written through a handle opened before
            {"readable_dirs": [tmp_path / "rt"], "readable_files": [source]},
        )
    ]
    assert "sandbox: seccomp" in capsys.readouterr().err


def test_coverage_data_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delitem(sys.modules, "coverage", raising=False)
    assert worker._coverage_data_dirs() == []

    class Config:
        data_file = str(tmp_path / ".coverage")

    class Current:
        config = Config()

    class Coverage:
        @staticmethod
        def current() -> Current | None:
            return active

    class Module:
        pass

    module = Module()
    module.Coverage = Coverage  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "coverage", module)
    active: Current | None = None
    assert worker._coverage_data_dirs() == []
    active = Current()
    assert worker._coverage_data_dirs() == [tmp_path.resolve()]


CHILD = textwrap.dedent("""
    import socket, sys
    from pathlib import Path
    from searchify_pdf.engines import sandbox
    allowed, out, other, source = map(Path, sys.argv[1:5])
    report = sandbox.apply(
        [allowed],
        [out, Path("/dev/null")],
        readable_dirs=sandbox.runtime_read_dirs(),
        readable_files=[source],
    )
    print(report.describe())
    if report.landlock_abi == 0:
        raise SystemExit(0)
    def attempt(name, action):
        try:
            action()
            print(name, "allowed")
        except OSError:
            print(name, "denied")
    attempt("write-allowed", lambda: (allowed / "a").write_text("x"))
    attempt("write-output", lambda: out.write_text("x"))
    attempt("write-other", lambda: (other / "a").write_text("x"))
    attempt("delete-output", out.unlink)
    attempt("read", lambda: Path(sys.executable).read_bytes()[:4])
    attempt("read-source", source.read_bytes)
    attempt("read-other", (other / "secret.txt").read_bytes)
    attempt("list-other", lambda: list(other.iterdir()))
    import json  # an import after confinement still loads from the runtime
    attempt("import", lambda: __import__("email.mime.text"))
    attempt("tcp", lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM))
    attempt("udp", lambda: socket.socket(socket.AF_INET6, socket.SOCK_DGRAM))
    attempt("unix", lambda: socket.socket(socket.AF_UNIX).close())
    attempt("devnull", lambda: open("/dev/null", "r+b").close())
    """)


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock and seccomp are Linux features")
def test_real_kernel_restrictions_in_a_child(tmp_path: Path) -> None:
    allowed, other = tmp_path / "allowed", tmp_path / "other"
    allowed.mkdir()
    other.mkdir()
    (other / "secret.txt").write_text("private")
    out, source = tmp_path / "out.pdf", tmp_path / "in.pdf"
    out.touch()
    source.write_text("pdf")
    env = {k: v for k, v in os.environ.items() if k != sandbox.DISABLE_ENV}
    if "COVERAGE_PROCESS_START" in env or "COV_CORE_SOURCE" in env:  # pragma: no cover
        env.pop("COVERAGE_PROCESS_START", None)
    done = subprocess.run(
        [sys.executable, "-c", CHILD, str(allowed), str(out), str(other), str(source)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=True,
    )
    lines = done.stdout.splitlines()
    if lines[0] == "sandbox: not available" or "landlock" not in lines[0]:
        pytest.skip(f"kernel without Landlock here: {lines[0]}")
    results = dict(line.split(" ", 1) for line in lines[1:])
    assert results == {
        "write-allowed": "allowed",
        "write-output": "allowed",
        "write-other": "denied",
        "delete-output": "denied",
        "read": "allowed",
        "read-source": "allowed",
        "read-other": "denied" if "reads" in lines[0] else "allowed",
        "list-other": "denied" if "reads" in lines[0] else "allowed",
        "import": "allowed",
        "tcp": "denied",
        "udp": "denied" if "seccomp" in lines[0] else results["udp"],
        "unix": "allowed",
        "devnull": "allowed",
    }
    assert not (other / "a").exists()


@pytest.mark.skipif(os.name == "nt", reason="Seatbelt profiles hold POSIX paths")
def test_seatbelt_profile_denies_writes_user_data_reads_and_ip(tmp_path: Path) -> None:
    from searchify_pdf.engines import sandbox_darwin

    out, odd = tmp_path / "out.pdf", tmp_path / 'we"ird\\name'
    text = sandbox_darwin.profile([tmp_path], [out], [Path("/opt/rt")], [odd])
    lines = text.splitlines()
    assert lines[:2] == ["(version 1)", "(allow default)"]
    assert "(deny network-outbound (remote ip))" in lines
    assert lines.index("(deny file-write*)") < next(
        i for i, line in enumerate(lines) if line.startswith("(allow file-write*")
    )
    root = str(tmp_path.resolve())
    assert f'(allow file-write* (subpath "{root}") (literal "{root}/out.pdf"))' in lines
    deny_reads = next(line for line in lines if line.startswith("(deny file-read-data"))
    assert '(subpath "/Users")' in deny_reads and '(subpath "/private/var/folders")' in deny_reads
    allow_reads = lines[-1]
    assert allow_reads.startswith("(allow file-read-data")
    assert '(subpath "/opt/rt")' in allow_reads
    assert '(literal "' + root + '/we\\"ird\\\\name")' in allow_reads  # quotes are escaped


def test_seatbelt_profile_without_read_restriction() -> None:
    from searchify_pdf.engines import sandbox_darwin

    text = sandbox_darwin.profile([], [], None, [])
    assert "file-read" not in text and "(allow file-write*" not in text
    assert "(deny file-write*)" in text


@pytest.mark.skipif(os.name == "nt", reason="Seatbelt profiles hold POSIX paths")
def test_macos_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(sandbox.DISABLE_ENV, raising=False)
    monkeypatch.setattr(sandbox.platform, "system", lambda: "Darwin")
    profiles: list[str] = []
    monkeypatch.setattr(sandbox, "_seatbelt", lambda text: profiles.append(text) or True)
    source = tmp_path / "in.pdf"
    source.touch()
    report = sandbox.apply([tmp_path], readable_dirs=[tmp_path], readable_files=[source])
    assert report == SandboxReport(seatbelt=True, seatbelt_reads=True)
    assert report.active
    assert report.describe() == "sandbox: seatbelt (writes, reads, network)"
    assert str(source.resolve()) in profiles[0] and "file-read-data" in profiles[0]
    monkeypatch.setenv(sandbox.DISABLE_ENV, sandbox.ALLOW_READS)
    assert sandbox.apply([tmp_path], readable_dirs=[tmp_path]).describe() == (
        "sandbox: seatbelt (writes, network)"
    )
    assert "file-read-data" not in profiles[-1]

    def refuse(text: str) -> bool:
        raise OSError("no sandbox_init")

    monkeypatch.setattr(sandbox, "_seatbelt", refuse)
    assert sandbox.apply([tmp_path]) == SandboxReport()


def test_windows_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(sandbox.DISABLE_ENV, raising=False)
    monkeypatch.setattr(sandbox.platform, "system", lambda: "Windows")
    seen: list[tuple[list[Path], list[Path]]] = []
    monkeypatch.setattr(sandbox, "_low_integrity", lambda d, f: seen.append((d, f)) or True)
    out = tmp_path / "out.pdf"
    report = sandbox.apply([tmp_path], [out, Path("nul"), Path(os.devnull)], readable_dirs=[])
    assert report == SandboxReport(low_integrity=True) and report.active
    assert report.describe() == "sandbox: low integrity (writes)"
    assert seen == [([tmp_path], [out])]  # the null device carries no label

    def fail(d: list[Path], f: list[Path]) -> bool:
        raise OSError("no advapi32")

    monkeypatch.setattr(sandbox, "_low_integrity", fail)
    assert sandbox.apply([tmp_path]) == SandboxReport()


def test_unknown_systems_are_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(sandbox.DISABLE_ENV, raising=False)
    monkeypatch.setattr(sandbox.platform, "system", lambda: "FreeBSD")
    assert sandbox.apply([Path(".")]) == SandboxReport()


NATIVE_CHILD = textwrap.dedent("""
    import socket, sys
    from pathlib import Path
    from searchify_pdf.engines import sandbox
    allowed, out, other, source = map(Path, sys.argv[1:5])
    report = sandbox.apply(
        [allowed], [out], readable_dirs=sandbox.runtime_read_dirs(), readable_files=[source]
    )
    print(report.describe())
    def attempt(name, action):
        try:
            action()
            print(name, "allowed")
        except OSError:
            print(name, "denied")
    attempt("write-allowed", lambda: (allowed / "a").write_text("x"))
    attempt("write-output", lambda: out.write_text("x"))
    attempt("write-other", lambda: (other / "a").write_text("x"))
    attempt("read-source", source.read_bytes)
    attempt("read-other", (other / "secret.txt").read_bytes)
    attempt("tcp", lambda: socket.create_connection(("127.0.0.1", int(sys.argv[5])), 5).close())
    """)


@pytest.mark.skipif(sys.platform not in {"darwin", "win32"}, reason="macOS/Windows layers")
def test_real_native_sandbox_in_a_child(tmp_path: Path) -> None:
    import socket

    allowed, other = tmp_path / "allowed", tmp_path / "other"
    allowed.mkdir()
    other.mkdir()
    (other / "secret.txt").write_text("private")
    out, source = tmp_path / "out.pdf", tmp_path / "in.pdf"
    out.touch()
    source.write_text("pdf")
    env = {k: v for k, v in os.environ.items() if k != sandbox.DISABLE_ENV}
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        done = subprocess.run(
            [sys.executable, "-c", NATIVE_CHILD, *map(str, (allowed, out, other, source, port))],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
            check=True,
            cwd=tmp_path,
        )
    lines = done.stdout.splitlines()
    results = dict(line.split(" ", 1) for line in lines[1:])
    if sys.platform == "darwin":
        assert lines[0] == "sandbox: seatbelt (writes, reads, network)", done.stderr
        denied_reads, denied_net = "denied", "denied"
    else:
        assert lines[0] == "sandbox: low integrity (writes)", done.stderr
        denied_reads, denied_net = "allowed", "allowed"  # Low integrity limits writes only
    assert results == {
        "write-allowed": "allowed",
        "write-output": "allowed",
        "write-other": "denied",
        "read-source": "allowed",
        "read-other": denied_reads,
        "tcp": denied_net,
    }
    assert not (other / "a").exists()
