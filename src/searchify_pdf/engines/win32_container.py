# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Win32 calls for AppContainer launches (#13, ADR 0016); policy is in ``containment``.

``subprocess`` can't start a process in an AppContainer: it passes only ``handle_list``
to ``CreateProcess``. This module makes the few calls needed directly. Every failure
raises :class:`ContainerError` naming the call and its error code. The DLLs are
injected, so the calls can be checked without Windows.
"""

from __future__ import annotations

import ctypes
import importlib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from searchify_pdf.platform.process import CREATE_NO_WINDOW

READ_EXECUTE = 0x001200A9  # FILE_GENERIC_READ | FILE_GENERIC_EXECUTE
MODIFY = 0x001301BF  # read, write, execute, delete; not WRITE_DAC or WRITE_OWNER

_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 4
_GRANT_ACCESS = 1
_REVOKE_ACCESS = 4
_TRUSTEE_IS_SID = 0
_TRUSTEE_IS_UNKNOWN = 0
_INHERIT = 0x3  # SUB_CONTAINERS_AND_OBJECTS_INHERIT
_TOKEN_QUERY = 0x0008
_TOKEN_IS_APP_CONTAINER = 29
_ATTRIBUTE_HANDLE_LIST = 0x00020002
_ATTRIBUTE_SECURITY_CAPABILITIES = 0x00020009
_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY = 0x0002000F
_ALL_APPLICATION_PACKAGES_OPT_OUT = 1
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_STARTF_USESTDHANDLES = 0x00000100
_DUPLICATE_SAME_ACCESS = 2
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 0x102


class ContainerError(OSError):
    """A Win32 call failed; the text names the call and its error code."""

    def __init__(self, call: str, code: int) -> None:
        super().__init__(f"{call} failed with 0x{code & 0xFFFFFFFF:08x}")
        self.call = call
        self.code = code & 0xFFFFFFFF


class Trustee(ctypes.Structure):
    _fields_ = [
        ("multiple", ctypes.c_void_p),
        ("operation", ctypes.c_int),
        ("form", ctypes.c_int),
        ("type", ctypes.c_int),
        ("sid", ctypes.c_void_p),
    ]


class ExplicitAccess(ctypes.Structure):
    _fields_ = [
        ("permissions", ctypes.c_uint32),
        ("mode", ctypes.c_int),
        ("inheritance", ctypes.c_uint32),
        ("trustee", Trustee),
    ]


class SecurityCapabilities(ctypes.Structure):
    _fields_ = [
        ("sid", ctypes.c_void_p),
        ("capabilities", ctypes.c_void_p),
        ("count", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("reserved", ctypes.c_wchar_p),
        ("desktop", ctypes.c_wchar_p),
        ("title", ctypes.c_wchar_p),
        ("x", ctypes.c_uint32),
        ("y", ctypes.c_uint32),
        ("x_size", ctypes.c_uint32),
        ("y_size", ctypes.c_uint32),
        ("x_chars", ctypes.c_uint32),
        ("y_chars", ctypes.c_uint32),
        ("fill", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("show", ctypes.c_uint16),
        ("reserved2_size", ctypes.c_uint16),
        ("reserved2", ctypes.c_void_p),
        ("stdin", ctypes.c_void_p),
        ("stdout", ctypes.c_void_p),
        ("stderr", ctypes.c_void_p),
        ("attributes", ctypes.c_void_p),
    ]


class ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("process", ctypes.c_void_p),
        ("thread", ctypes.c_void_p),
        ("pid", ctypes.c_uint32),
        ("tid", ctypes.c_uint32),
    ]


def environment_block(env: Mapping[str, str]) -> str:
    """``CreateProcess`` environment: sorted ``NAME=value`` entries, each NUL-terminated."""
    for name, value in env.items():
        if "\0" in name or "\0" in value:
            raise ValueError("embedded null character in the environment")
    entries = sorted(env.items(), key=lambda item: item[0].upper())
    return "".join(f"{name}={value}\0" for name, value in entries) + "\0"


class Win32:
    def __init__(
        self,
        kernel: Any,
        advapi: Any,
        userenv: Any,
        last_error: Callable[[], int],
        os_handle: Callable[[int], int],
    ) -> None:
        self._kernel, self._advapi, self._userenv = kernel, advapi, userenv
        self._last_error, self._os_handle = last_error, os_handle
        pointer, dword, text = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p
        # Declared once here: an undeclared 64-bit handle or pointer would be truncated.
        for library, name, result, arguments in (
            (userenv, "CreateAppContainerProfile", dword, [text] * 3 + [pointer, dword, pointer]),
            (userenv, "DeriveAppContainerSidFromAppContainerName", dword, [text, pointer]),
            (userenv, "DeleteAppContainerProfile", dword, [text]),
            (advapi, "FreeSid", pointer, [pointer]),
            (advapi, "GetNamedSecurityInfoW", dword, [text, dword, dword] + [pointer] * 5),
            (advapi, "SetNamedSecurityInfoW", dword, [text, dword, dword] + [pointer] * 4),
            (advapi, "SetEntriesInAclW", dword, [dword, pointer, pointer, pointer]),
            (advapi, "OpenProcessToken", dword, [pointer, dword, pointer]),
            (advapi, "GetTokenInformation", dword, [pointer, dword, pointer, dword, pointer]),
            (kernel, "LocalFree", pointer, [pointer]),
            (kernel, "GetCurrentProcess", pointer, []),
            (kernel, "CloseHandle", dword, [pointer]),
            (
                kernel,
                "DuplicateHandle",
                dword,
                [pointer, pointer, pointer, pointer, dword, dword, dword],
            ),
            (
                kernel,
                "InitializeProcThreadAttributeList",
                dword,
                [pointer, dword, dword, pointer],
            ),
            (
                kernel,
                "UpdateProcThreadAttribute",
                dword,
                [pointer, dword, ctypes.c_size_t, pointer, ctypes.c_size_t, pointer, pointer],
            ),
            (kernel, "DeleteProcThreadAttributeList", None, [pointer]),
            (
                kernel,
                "CreateProcessW",
                dword,
                [text, pointer, pointer, pointer, dword, dword, pointer, text, pointer, pointer],
            ),
            (kernel, "WaitForSingleObject", dword, [pointer, dword]),
            (kernel, "GetExitCodeProcess", dword, [pointer, pointer]),
            (kernel, "TerminateProcess", dword, [pointer, dword]),
        ):
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments

    def _require(self, result: int, call: str) -> None:
        """For calls that return zero on failure and set the last error."""
        if not result:
            raise ContainerError(call, self._last_error())

    @staticmethod
    def _status(result: int, call: str) -> None:
        """For calls that return an error code or HRESULT, zero meaning success."""
        if result != 0:
            raise ContainerError(call, result)

    # --- container identity ---------------------------------------------------------------
    def create_profile(self, name: str) -> int:
        """Create the per-user profile ``name`` without capabilities; returns its SID."""
        sid = ctypes.c_void_p()
        self._status(
            self._userenv.CreateAppContainerProfile(
                name, "Searchify PDF parser", "Searchify PDF parser", None, 0, ctypes.byref(sid)
            ),
            "CreateAppContainerProfile",
        )
        return sid.value or 0

    def derive_sid(self, name: str) -> int:
        sid = ctypes.c_void_p()
        self._status(
            self._userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid)),
            "DeriveAppContainerSidFromAppContainerName",
        )
        return sid.value or 0

    def delete_profile(self, name: str) -> None:
        self._status(self._userenv.DeleteAppContainerProfile(name), "DeleteAppContainerProfile")

    def free_sid(self, sid: int) -> None:
        self._advapi.FreeSid(sid)

    # --- file access ----------------------------------------------------------------------
    def grant(self, path: Path, sid: int, rights: int) -> None:
        """Add an allow entry for ``sid``; folders pass it on to everything inside."""
        self._edit_acl(path, sid, _GRANT_ACCESS, rights, _INHERIT if path.is_dir() else 0)

    def revoke(self, path: Path, sid: int) -> None:
        """Remove every entry for ``sid``; all other entries stay as they are."""
        self._edit_acl(path, sid, _REVOKE_ACCESS, 0, 0)

    def _edit_acl(self, path: Path, sid: int, mode: int, rights: int, inheritance: int) -> None:
        old, new, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        self._status(
            self._advapi.GetNamedSecurityInfoW(
                str(path),
                _SE_FILE_OBJECT,
                _DACL_SECURITY_INFORMATION,
                None,
                None,
                ctypes.byref(old),
                None,
                ctypes.byref(descriptor),
            ),
            "GetNamedSecurityInfoW",
        )
        try:
            if not old.value:
                # No DACL means "everyone may do anything" (or a file system without ACLs).
                # Building one from our entry alone would lock the user out: never write it.
                raise ContainerError("GetNamedSecurityInfoW (no DACL)", 0)
            entry = ExplicitAccess(
                rights,
                mode,
                inheritance,
                Trustee(None, 0, _TRUSTEE_IS_SID, _TRUSTEE_IS_UNKNOWN, sid),
            )
            self._status(
                self._advapi.SetEntriesInAclW(1, ctypes.byref(entry), old, ctypes.byref(new)),
                "SetEntriesInAclW",
            )
            self._status(
                self._advapi.SetNamedSecurityInfoW(
                    str(path), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None, new, None
                ),
                "SetNamedSecurityInfoW",
            )
        finally:
            for allocated in (new, descriptor):
                if allocated.value:
                    self._kernel.LocalFree(allocated)

    # --- processes ------------------------------------------------------------------------
    def inheritable(self, fd: int) -> int:
        """A new inheritable handle to the file behind ``fd``; close it after the launch."""
        this = self._kernel.GetCurrentProcess()
        duplicate = ctypes.c_void_p()
        self._require(
            self._kernel.DuplicateHandle(
                this,
                self._os_handle(fd),
                this,
                ctypes.byref(duplicate),
                0,
                True,
                _DUPLICATE_SAME_ACCESS,
            ),
            "DuplicateHandle",
        )
        return duplicate.value or 0

    def close(self, handle: int) -> None:
        self._kernel.CloseHandle(handle)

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
        """Start ``command`` in the container; returns its process handle and pid.

        The child inherits exactly the given handles, which must all be different.
        """
        handles = (ctypes.c_void_p * (3 + len(extra_handles)))(*std_handles, *extra_handles)
        capabilities = SecurityCapabilities(sid, None, 0, 0)  # none: no network
        policy = ctypes.c_uint32(_ALL_APPLICATION_PACKAGES_OPT_OUT)
        attributes: list[tuple[int, Any]] = [
            (_ATTRIBUTE_SECURITY_CAPABILITIES, capabilities),
            (_ATTRIBUTE_HANDLE_LIST, handles),
        ]
        if lpac:
            attributes.append((_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY, policy))
        size = ctypes.c_size_t()
        # The first call only reports the size; it always "fails".
        self._kernel.InitializeProcThreadAttributeList(None, len(attributes), 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(max(size.value, 1))
        self._require(
            self._kernel.InitializeProcThreadAttributeList(
                buffer, len(attributes), 0, ctypes.byref(size)
            ),
            "InitializeProcThreadAttributeList",
        )
        try:
            for attribute, value in attributes:
                self._require(
                    self._kernel.UpdateProcThreadAttribute(
                        buffer, 0, attribute, ctypes.byref(value), ctypes.sizeof(value), None, None
                    ),
                    f"UpdateProcThreadAttribute(0x{attribute:x})",
                )
            startup = StartupInfoEx(
                cb=ctypes.sizeof(StartupInfoEx),
                flags=_STARTF_USESTDHANDLES,
                stdin=std_handles[0],
                stdout=std_handles[1],
                stderr=std_handles[2],
                attributes=ctypes.addressof(buffer),
            )
            environment = ctypes.create_unicode_buffer(environment_block(env))
            line = ctypes.create_unicode_buffer(command_line)  # the call may write to it
            started = ProcessInformation()
            self._require(
                self._kernel.CreateProcessW(
                    command[0],
                    line,
                    None,
                    None,
                    True,
                    _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT | CREATE_NO_WINDOW,
                    environment,
                    str(cwd),
                    ctypes.byref(startup),
                    ctypes.byref(started),
                ),
                "CreateProcessW",
            )
        finally:
            self._kernel.DeleteProcThreadAttributeList(buffer)
        self.close(started.thread)
        return started.process, started.pid

    def wait(self, process: int, milliseconds: int) -> int | None:
        """The exit code, or None when the process is still running after the wait."""
        result = self._kernel.WaitForSingleObject(process, milliseconds)
        if result == _WAIT_TIMEOUT:
            return None
        if result != _WAIT_OBJECT_0:
            raise ContainerError("WaitForSingleObject", self._last_error())
        code = ctypes.c_uint32()
        self._require(
            self._kernel.GetExitCodeProcess(process, ctypes.byref(code)), "GetExitCodeProcess"
        )
        return code.value

    def terminate(self, process: int) -> None:
        """Best effort: fails harmlessly when the process has just ended by itself."""
        self._kernel.TerminateProcess(process, 1)

    def in_app_container(self) -> bool:
        """What this process's own token says, whatever the environment claims."""
        token = ctypes.c_void_p()
        self._require(
            self._advapi.OpenProcessToken(
                self._kernel.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)
            ),
            "OpenProcessToken",
        )
        try:
            value, size = ctypes.c_uint32(), ctypes.c_uint32()
            self._require(
                self._advapi.GetTokenInformation(
                    token,
                    _TOKEN_IS_APP_CONTAINER,
                    ctypes.byref(value),
                    ctypes.sizeof(value),
                    ctypes.byref(size),
                ),
                "GetTokenInformation",
            )
            return value.value != 0
        finally:
            self.close(token.value or 0)


def load() -> Win32:  # pragma: no cover - ctypes has no WinDLL off Windows
    windll, last_error = getattr(ctypes, "WinDLL"), getattr(ctypes, "get_last_error")  # noqa: B009
    kernel, advapi, userenv = (
        windll(name, use_last_error=True) for name in ("kernel32", "advapi32", "userenv")
    )
    get_osfhandle = importlib.import_module("msvcrt").get_osfhandle
    return Win32(kernel, advapi, userenv, last_error, get_osfhandle)
