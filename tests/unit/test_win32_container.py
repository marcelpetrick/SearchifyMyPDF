# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The Win32 calls behind the AppContainer, against fake DLLs (#13).

They check what is passed to Windows and that nothing leaks on failure. Whether Windows
accepts it is checked by the real tests in ``test_containment.py`` on the native runner.
"""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Any

import pytest

from searchify_pdf.engines import win32_container as win
from searchify_pdf.engines.win32_container import ContainerError, Win32

SID, OLD_ACL, DESCRIPTOR, NEW_ACL = 0x1111, 0x2222, 0x3333, 0x4444


def put(pointer: Any, value: int) -> None:
    pointer._obj.value = value


class Dll:
    """Every function succeeds (returning ``default``) unless ``results`` says otherwise."""

    def __init__(self, default: int, effects: dict[str, Any]) -> None:
        self.default, self.effects = default, effects
        self.results: dict[str, int] = {}
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.functions: dict[str, Any] = {}

    def __getattr__(self, name: str) -> Any:
        def function(*args: Any) -> int:
            self.calls.append((name, args))
            if name in self.results:
                return self.results[name]
            effect = self.effects.get(name)
            result = effect(*args) if effect else None
            return self.default if result is None else result

        return self.functions.setdefault(name, function)

    def named(self, name: str) -> list[tuple[Any, ...]]:
        return [args for called, args in self.calls if called == name]


class Fakes:
    def __init__(self) -> None:
        self.attributes: dict[int, Any] = {}
        self.launched: dict[str, Any] = {}

        def acl(*args: Any) -> None:
            put(args[5], OLD_ACL)
            put(args[7], DESCRIPTOR)

        def attribute_size(buffer: Any, count: int, _: int, size: Any) -> int:
            if buffer is None:
                size._obj.value = 48
                return 0
            return 1

        def update(_b: Any, _f: int, attribute: int, value: Any, size: int, *_: Any) -> None:
            assert size == ctypes.sizeof(value._obj)
            self.attributes[attribute] = value._obj

        def create(app: str, line: Any, *rest: Any) -> None:
            startup, started = rest[6]._obj, rest[7]._obj
            self.launched = {
                "app": app,
                "line": line.value,
                "inherit": rest[2],
                "flags": rest[3],
                "env": rest[4][:],
                "cwd": rest[5],
                "std": (startup.stdin, startup.stdout, startup.stderr),
                "use_std": startup.flags,
                "cb": startup.cb,
            }
            started.process, started.thread, started.pid = 71, 72, 4242

        def exit_code(_: int, code: Any) -> None:
            code._obj.value = 5

        def token_information(_t: Any, kind: int, value: Any, *_: Any) -> None:
            assert kind == 29
            value._obj.value = self.contained

        self.contained = 1
        self.kernel = Dll(
            1,
            {
                "InitializeProcThreadAttributeList": attribute_size,
                "UpdateProcThreadAttribute": update,
                "CreateProcessW": create,
                "WaitForSingleObject": lambda *_: 0,
                "GetExitCodeProcess": exit_code,
                "GetCurrentProcess": lambda: 99,
                "DuplicateHandle": lambda *a: put(a[3], a[1] + 1000),
            },
        )
        self.advapi = Dll(
            0,
            {
                "GetNamedSecurityInfoW": acl,
                "SetEntriesInAclW": lambda _n, _e, _o, new: put(new, NEW_ACL),
                "OpenProcessToken": lambda _p, _a, token: put(token, 55) or 1,
                "GetTokenInformation": lambda *a: token_information(*a) or 1,
            },
        )
        self.userenv = Dll(
            0,
            {
                "CreateAppContainerProfile": lambda *a: put(a[5], SID),
                "DeriveAppContainerSidFromAppContainerName": lambda _n, sid: put(sid, SID),
            },
        )
        self.api = Win32(self.kernel, self.advapi, self.userenv, lambda: 5, lambda fd: fd * 10)


@pytest.fixture
def fakes() -> Fakes:
    return Fakes()


def test_profile_has_no_capabilities(fakes: Fakes) -> None:
    assert fakes.api.create_profile("name") == SID
    name, _, _, capabilities, count, _ = fakes.userenv.named("CreateAppContainerProfile")[0]
    assert (name, capabilities, count) == ("name", None, 0)
    assert fakes.api.derive_sid("name") == SID
    fakes.api.delete_profile("name")
    fakes.api.free_sid(SID)
    assert fakes.advapi.named("FreeSid") == [(SID,)]


@pytest.mark.parametrize(
    ("library", "function", "call"),
    [
        ("userenv", "CreateAppContainerProfile", lambda api: api.create_profile("n")),
        ("userenv", "DeriveAppContainerSidFromAppContainerName", lambda api: api.derive_sid("n")),
        ("userenv", "DeleteAppContainerProfile", lambda api: api.delete_profile("n")),
    ],
)
def test_profile_failures_carry_the_hresult(
    fakes: Fakes, library: str, function: str, call: Any
) -> None:
    getattr(fakes, library).results[function] = 0x80070005
    with pytest.raises(ContainerError, match=f"{function} failed with 0x80070005") as info:
        call(fakes.api)
    assert info.value.call == function and info.value.code == 0x80070005


def test_grants_extend_the_existing_permissions(fakes: Fakes, tmp_path: Path) -> None:
    file = tmp_path / "app.exe"
    file.touch()
    entries: list[tuple[int, ...]] = []

    def record(count: int, entry: Any, old: Any, new: Any) -> None:
        item = entry._obj
        entries.append((count, item.permissions, item.mode, item.inheritance, item.trustee.sid))
        assert old.value == OLD_ACL  # merged into what is there, never replacing it
        put(new, NEW_ACL)

    fakes.advapi.effects["SetEntriesInAclW"] = record
    fakes.api.grant(tmp_path, SID, win.READ_EXECUTE)
    fakes.api.grant(file, SID, win.READ_EXECUTE)
    fakes.api.revoke(tmp_path, SID)
    assert entries == [
        (1, win.READ_EXECUTE, 1, 3, SID),  # a folder passes it on
        (1, win.READ_EXECUTE, 1, 0, SID),
        (1, 0, 4, 0, SID),
    ]
    written = fakes.advapi.named("SetNamedSecurityInfoW")
    assert [args[0] for args in written] == [str(tmp_path), str(file), str(tmp_path)]
    assert all(args[2] == 4 and args[5].value == NEW_ACL for args in written)  # only the DACL
    freed = [args[0].value for args in fakes.kernel.named("LocalFree")]
    assert freed == [NEW_ACL, DESCRIPTOR] * 3


def test_a_file_without_a_permission_list_is_never_given_one(fakes: Fakes, tmp_path: Path) -> None:
    fakes.advapi.effects["GetNamedSecurityInfoW"] = lambda *a: put(a[7], DESCRIPTOR)
    with pytest.raises(ContainerError, match="no DACL"):
        fakes.api.grant(tmp_path, SID, win.MODIFY)
    assert not fakes.advapi.named("SetNamedSecurityInfoW")
    assert [args[0].value for args in fakes.kernel.named("LocalFree")] == [DESCRIPTOR]


@pytest.mark.parametrize(
    ("function", "freed"),
    [
        ("GetNamedSecurityInfoW", []),
        ("SetEntriesInAclW", [DESCRIPTOR]),
        ("SetNamedSecurityInfoW", [NEW_ACL, DESCRIPTOR]),
    ],
)
def test_grant_failures_free_what_was_allocated(
    fakes: Fakes, tmp_path: Path, function: str, freed: list[int]
) -> None:
    fakes.advapi.results[function] = 5
    with pytest.raises(ContainerError, match=f"{function} failed with 0x00000005"):
        fakes.api.grant(tmp_path, SID, win.MODIFY)
    assert [args[0].value for args in fakes.kernel.named("LocalFree")] == freed


def launch(fakes: Fakes, tmp_path: Path, **kw: Any) -> tuple[int, int]:
    return fakes.api.launch(
        SID,
        ["C:\\app.exe", "a b"],
        'C:\\app.exe "a b"',
        env={"b": "2", "A": "1"},
        cwd=tmp_path,
        std_handles=(11, 12, 13),
        **kw,
    )


def test_launch_confines_and_limits_inheritance(fakes: Fakes, tmp_path: Path) -> None:
    assert launch(fakes, tmp_path, extra_handles=[14, 15]) == (71, 4242)
    assert set(fakes.attributes) == {0x00020009, 0x00020002}
    capabilities = fakes.attributes[0x00020009]
    assert (capabilities.sid, capabilities.capabilities, capabilities.count) == (SID, None, 0)
    assert list(fakes.attributes[0x00020002]) == [11, 12, 13, 14, 15]
    assert fakes.launched == {
        "app": "C:\\app.exe",
        "line": 'C:\\app.exe "a b"',
        "inherit": True,
        "flags": 0x08080400,  # CREATE_NO_WINDOW: the user's Ctrl+C must not reach it
        "env": "A=1\0b=2\0\0\0",  # ends with an empty entry
        "cwd": str(tmp_path),
        "std": (11, 12, 13),
        "use_std": 0x100,
        "cb": ctypes.sizeof(win.StartupInfoEx),
    }
    assert fakes.kernel.named("CloseHandle") == [(72,)]  # the thread; the process is kept
    assert len(fakes.kernel.named("DeleteProcThreadAttributeList")) == 1


def test_lpac_opts_out_of_all_application_packages(fakes: Fakes, tmp_path: Path) -> None:
    launch(fakes, tmp_path, lpac=True)
    assert fakes.attributes[0x0002000F].value == 1
    assert list(fakes.attributes[0x00020002]) == [11, 12, 13]


@pytest.mark.parametrize("function", ["UpdateProcThreadAttribute", "CreateProcessW"])
def test_launch_failures_release_the_attributes(
    fakes: Fakes, tmp_path: Path, function: str
) -> None:
    fakes.kernel.results[function] = 0
    with pytest.raises(ContainerError, match=function):
        launch(fakes, tmp_path)
    assert len(fakes.kernel.named("DeleteProcThreadAttributeList")) == 1


def test_no_launch_without_an_attribute_list(fakes: Fakes, tmp_path: Path) -> None:
    fakes.kernel.results["InitializeProcThreadAttributeList"] = 0
    with pytest.raises(ContainerError, match="InitializeProcThreadAttributeList"):
        launch(fakes, tmp_path)
    assert not fakes.kernel.named("CreateProcessW")


def test_environment_values_cannot_smuggle_entries() -> None:
    with pytest.raises(ValueError, match="null"):
        win.environment_block({"A": "1\0B=2"})
    with pytest.raises(ValueError, match="null"):
        win.environment_block({"A\0B": "1"})


def test_inheritable_duplicates(fakes: Fakes) -> None:
    assert fakes.api.inheritable(3) == 1030
    args = fakes.kernel.named("DuplicateHandle")[0]
    assert args[5] is True and args[6] == 2
    fakes.kernel.results["DuplicateHandle"] = 0
    with pytest.raises(ContainerError, match="DuplicateHandle"):
        fakes.api.inheritable(3)


def test_wait_and_terminate(fakes: Fakes) -> None:
    assert fakes.api.wait(71, 10) == 5
    fakes.kernel.results["WaitForSingleObject"] = 0x102
    assert fakes.api.wait(71, 10) is None
    fakes.kernel.results["WaitForSingleObject"] = 0xFFFFFFFF
    with pytest.raises(ContainerError, match="WaitForSingleObject"):
        fakes.api.wait(71, 10)
    fakes.api.terminate(71)
    assert fakes.kernel.named("TerminateProcess") == [(71, 1)]


def test_the_token_says_whether_we_are_contained(fakes: Fakes) -> None:
    assert fakes.api.in_app_container() is True
    fakes.contained = 0
    assert fakes.api.in_app_container() is False
    assert fakes.kernel.named("CloseHandle") == [(55,), (55,)]
    fakes.advapi.results["OpenProcessToken"] = 0
    with pytest.raises(ContainerError, match="OpenProcessToken"):
        fakes.api.in_app_container()
