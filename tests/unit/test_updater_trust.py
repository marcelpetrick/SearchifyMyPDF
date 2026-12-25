# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Signature, signed file list and bounded download of the self-update (#2, ADR 0019)."""

from __future__ import annotations

import base64
import errno
import http.client
import os
import ssl
import threading
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from searchify_pdf import __version__
from searchify_pdf.platform.updates import RELEASES_PAGE
from searchify_pdf.updater import download, keys, trust
from searchify_pdf.updater.problems import UpdateError, UpdateProblem
from tests.updatekit import Response, new_key

HASH = "a" * 64


def problem_of(call: Any, *args: Any, **kwargs: Any) -> UpdateError:
    with pytest.raises(UpdateError) as caught:
        call(*args, **kwargs)
    return caught.value


# ---------------------------------------------------------------------------- trust
def test_every_built_in_key_is_valid() -> None:
    assert len(trust.decode_keys(keys.TRUSTED_KEYS)) == len(keys.TRUSTED_KEYS)


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Linux", "x86_64", "searchify-pdf-1.2.3-linux-x86_64"),
        ("Windows", "AMD64", "searchify-pdf-1.2.3-windows-x86_64.exe"),
        ("Darwin", "arm64", "searchify-pdf-1.2.3-macos-arm64"),
        ("Linux", "aarch64", None),
        ("Darwin", "x86_64", "searchify-pdf-1.2.3-macos-x86_64"),
        ("Darwin", "ppc64", None),
        ("FreeBSD", "x86_64", None),
    ],
)
def test_asset_name(system: str, machine: str, expected: str | None) -> None:
    assert trust.asset_name("1.2.3", system, machine) == expected


def test_signature_accepts_any_trusted_key_and_nothing_else() -> None:
    old, old_public = new_key()
    new, new_public = new_key()
    data = b"sums"
    trust.verify_signature(data, old.sign(data), [old_public, new_public])
    trust.verify_signature(data, new.sign(data), [old_public, new_public])  # rotation
    for arguments in (
        (data, new.sign(data), [old_public]),  # wrong key
        (b"sumz", old.sign(data), [old_public]),  # altered content
        (data, old.sign(data)[:-1], [old_public]),
        (data, b"", [old_public]),
        (data, old.sign(data), []),  # no key: fail closed
        (data, old.sign(data), ["not base64!", base64.b64encode(b"short").decode()]),
    ):
        assert problem_of(trust.verify_signature, *arguments).problem is (
            UpdateProblem.BAD_SIGNATURE
        )


def test_signed_digest() -> None:
    sums = f"{HASH}  LICENSE.txt\n{'b' * 64} *app-1.0.0\n".encode()
    assert trust.signed_digest(sums, "app-1.0.0") == "b" * 64
    assert trust.signed_digest(sums, "LICENSE.txt") == HASH


@pytest.mark.parametrize(
    "sums",
    [
        b"",
        f"{HASH}  app-1.0.0\n".encode(),  # another version only
        f"{HASH}  app-2.0.0\n{HASH}  app-2.0.0\n".encode(),  # ambiguous
        f"{HASH}  ../app-2.0.0\n{HASH}  app-2.0.0\n".encode(),
        f"{HASH[:-1]}  app-2.0.0\n".encode(),
        f"{HASH}  äpp\n{HASH}  app-2.0.0\n".encode(),
    ],
)
def test_signed_digest_rejects_missing_names_and_malformed_lists(sums: bytes) -> None:
    error = problem_of(trust.signed_digest, sums, "app-2.0.0")
    assert error.problem is UpdateProblem.NOT_IN_RELEASE


def test_update_error_text() -> None:
    assert str(UpdateError(UpdateProblem.BUSY)) == "busy"
    assert str(UpdateError(UpdateProblem.BUSY, "why")) == "busy: why"


# ------------------------------------------------------------------------- download
def fetch(response: Any, target: Path, **changes: Any) -> list[tuple[int, int]]:
    seen: list[tuple[int, int]] = []
    options: dict[str, Any] = {
        "free_bytes": lambda: 10_000,
        "progress": lambda done, total: seen.append((done, total)),
        "cancel": threading.Event(),
        "opener": lambda url: response,
    }
    download.fetch_executable("https://x/app", target, **{**options, **changes})
    return seen


def test_executable_download_is_complete_and_not_executable(tmp_path: Path) -> None:
    target = tmp_path / "new"
    assert fetch(Response(b"x" * 100), target) == [(100, 100)]
    assert target.read_bytes() == b"x" * 100
    if os.name == "posix":
        assert target.stat().st_mode & 0o777 == 0o600
    # An existing file (or a planted symlink) is never written through.
    assert problem_of(fetch, Response(b"y"), target).problem is UpdateProblem.WRITE_FAILED
    assert target.read_bytes() == b"x" * 100


@pytest.mark.parametrize("length", ["", "-5", "many"])
def test_download_without_usable_length(tmp_path: Path, length: str) -> None:
    assert fetch(Response(b"abc", length), tmp_path / "new") == [(3, 0)]


def test_truncated_download(tmp_path: Path) -> None:
    error = problem_of(fetch, Response(b"abc", "10"), tmp_path / "new")
    assert error.problem is UpdateProblem.DOWNLOAD_FAILED and error.detail == "3 of 10 bytes"


def test_download_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    full = problem_of(fetch, Response(b"abc"), tmp_path / "a", free_bytes=lambda: 2)
    assert full.problem is UpdateProblem.DISK_FULL and not (tmp_path / "a").exists()
    monkeypatch.setattr(download, "MAX_EXECUTABLE_BYTES", 2)
    large = problem_of(fetch, Response(b"abc", ""), tmp_path / "b")
    assert (large.problem, large.detail) == (UpdateProblem.DOWNLOAD_FAILED, "file too large")
    times = iter([0.0, download.EXECUTABLE_SECONDS + 1])
    slow = problem_of(fetch, Response(b"a"), tmp_path / "c", clock=lambda: next(times))
    assert slow.detail == "time limit exceeded"
    cancel = threading.Event()
    cancel.set()
    cancelled = problem_of(fetch, Response(b"a"), tmp_path / "d", cancel=cancel)
    assert cancelled.problem is UpdateProblem.CANCELLED


def test_connection_lost_during_the_download(tmp_path: Path) -> None:
    class Broken(Response):
        def read1(self, size: int | None = -1, /) -> bytes:
            raise ConnectionResetError("reset")

    error = problem_of(fetch, Broken(b"abc"), tmp_path / "new")
    assert (error.problem, error.detail) == (UpdateProblem.DOWNLOAD_FAILED, "reset")


def test_disk_full_while_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fsync(fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(download.os, "fsync", fsync)
    error = problem_of(fetch, Response(b"abc"), tmp_path / "new")
    assert error.problem is UpdateProblem.DISK_FULL


@pytest.mark.parametrize(
    ("exc", "detail"),
    [
        (urllib.error.URLError("offline"), "offline"),
        (ssl.SSLCertVerificationError("bad cert"), "bad cert"),
        (http.client.BadStatusLine("nonsense"), "nonsense"),
        (TimeoutError(), "TimeoutError"),
    ],
)
def test_connection_failures(tmp_path: Path, exc: Exception, detail: str) -> None:
    def opener(url: str) -> Any:
        raise exc

    for error in (
        problem_of(fetch, None, tmp_path / "new", opener=opener),
        problem_of(download.fetch_metadata, "https://x", cancel=threading.Event(), opener=opener),
    ):
        assert error.problem is UpdateProblem.DOWNLOAD_FAILED and detail in error.detail


def test_metadata_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    def get(body: bytes) -> bytes:
        return download.fetch_metadata(
            "https://x", cancel=threading.Event(), opener=lambda url: Response(body)
        )

    monkeypatch.setattr(download, "MAX_METADATA_BYTES", 3)
    assert get(b"abc") == b"abc"
    assert problem_of(get, b"abcd").detail == "file too large"


def test_asset_url_is_built_from_this_project() -> None:
    assert download.asset_url("1.2.3", "app") == f"{RELEASES_PAGE}/download/v1.2.3/app"


def test_redirects_must_stay_on_https() -> None:
    handler = download.HttpsOnlyRedirects()
    request = urllib.request.Request("https://github.com/x")
    arguments = (request, None, 302, "Found", Message())
    target = "https://objects.example/x"
    followed = handler.redirect_request(*arguments, target)  # type: ignore[arg-type]
    assert followed is not None and followed.full_url == target
    for url in ("http://objects.example/x", "ftp://objects.example/x", "file:///etc/passwd"):
        with pytest.raises(urllib.error.URLError, match="insecure"):
            handler.redirect_request(*arguments, url)  # type: ignore[arg-type]


def test_open_url_verifies_tls_and_sends_a_generic_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    class Opener:
        def open(self, request: urllib.request.Request, timeout: float) -> str:
            seen.update(request=request, timeout=timeout)
            return "response"

    def build_opener(*handlers: Any) -> Opener:
        seen["handlers"] = handlers
        return Opener()

    monkeypatch.setattr(urllib.request, "build_opener", build_opener)
    assert download.open_url("https://github.com/x") == "response"
    assert seen["request"].header_items() == [("User-agent", f"searchify-pdf/{__version__}")]
    assert seen["timeout"] == download.TIMEOUT_SECONDS
    https, redirects = seen["handlers"]
    assert https._context.verify_mode == ssl.CERT_REQUIRED and https._context.check_hostname
    assert isinstance(redirects, download.HttpsOnlyRedirects)
