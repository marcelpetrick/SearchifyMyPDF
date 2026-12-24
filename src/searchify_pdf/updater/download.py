# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Bounded HTTPS downloads of release files (ADR 0019).

TLS uses the operating system's certificate store like the update check (ADR 0014).
Size and total time are limited, redirects must stay on HTTPS, and the user can cancel.
"""

from __future__ import annotations

import http.client
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, Any

from searchify_pdf import APP_ID, __version__
from searchify_pdf.platform.updates import RELEASES_PAGE, TIMEOUT_SECONDS, tls_context
from searchify_pdf.storage.atomic import classify_os_error
from searchify_pdf.updater.problems import UpdateError, UpdateProblem

MAX_METADATA_BYTES = 256 * 1024
MAX_EXECUTABLE_BYTES = 500 * 1024 * 1024
METADATA_SECONDS = 60.0
EXECUTABLE_SECONDS = 3600.0
CHUNK_BYTES = 256 * 1024

Opener = Callable[[str], http.client.HTTPResponse]
Progress = Callable[[int, int], None]  # bytes so far, total bytes (0 when unknown)


class HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """GitHub redirects release files to its storage host; never follow one off HTTPS."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise urllib.error.URLError("redirect to an insecure address refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def asset_url(version: str, name: str) -> str:
    """Address of a release file; built here, never taken from a server's answer."""
    return f"{RELEASES_PAGE}/download/v{version}/{name}"


def open_url(url: str) -> http.client.HTTPResponse:
    request = urllib.request.Request(  # noqa: S310 - always an https URL from asset_url
        url, headers={"User-Agent": f"{APP_ID}/{__version__}"}
    )
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=tls_context()), HttpsOnlyRedirects()
    )
    response: http.client.HTTPResponse = opener.open(request, timeout=TIMEOUT_SECONDS)
    return response


def _declared_length(response: http.client.HTTPResponse) -> int:
    value = response.headers.get("Content-Length", "")
    return int(value) if value.isascii() and value.isdigit() else 0


def _network_error(exc: Exception) -> UpdateError:
    return UpdateError(UpdateProblem.DOWNLOAD_FAILED, str(exc) or type(exc).__name__)


def _receive(
    response: http.client.HTTPResponse,
    *,
    limit: int,
    seconds: float,
    cancel: threading.Event,
    clock: Callable[[], float],
) -> Iterator[bytes]:
    """The body in pieces; raises when it is too large, too slow or incomplete."""
    declared = _declared_length(response)
    deadline = clock() + seconds
    received = 0
    while True:
        if cancel.is_set():
            raise UpdateError(UpdateProblem.CANCELLED)
        if clock() > deadline:
            raise UpdateError(UpdateProblem.DOWNLOAD_FAILED, "time limit exceeded")
        # read1 returns after one network read, so a trickling server cannot hide from
        # the time limit or from Cancel.
        try:
            chunk = response.read1(CHUNK_BYTES)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise _network_error(exc) from exc
        if not chunk:
            break
        received += len(chunk)
        if received > limit:
            raise UpdateError(UpdateProblem.DOWNLOAD_FAILED, "file too large")
        yield chunk
    if declared and received != declared:
        raise UpdateError(UpdateProblem.DOWNLOAD_FAILED, f"{received} of {declared} bytes")


def fetch_metadata(
    url: str,
    *,
    cancel: threading.Event,
    opener: Opener = open_url,
    clock: Callable[[], float] = time.monotonic,
) -> bytes:
    """A small file (checksums, signature) as bytes."""
    try:
        with opener(url) as response:
            return b"".join(
                _receive(
                    response,
                    limit=MAX_METADATA_BYTES,
                    seconds=METADATA_SECONDS,
                    cancel=cancel,
                    clock=clock,
                )
            )
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise _network_error(exc) from exc


def write_problem(exc: OSError) -> UpdateError:
    full = classify_os_error(exc) == "disk_full"
    return UpdateError(UpdateProblem.DISK_FULL if full else UpdateProblem.WRITE_FAILED, str(exc))


def fetch_executable(
    url: str,
    target: Path,
    *,
    free_bytes: Callable[[], int],
    progress: Progress,
    cancel: threading.Event,
    opener: Opener = open_url,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Download into the new file ``target`` (not executable), flushed to disk."""
    try:
        with opener(url) as response:
            total = _declared_length(response)
            if total > free_bytes():
                raise UpdateError(UpdateProblem.DISK_FULL)
            chunks = _receive(
                response,
                limit=MAX_EXECUTABLE_BYTES,
                seconds=EXECUTABLE_SECONDS,
                cancel=cancel,
                clock=clock,
            )
            _write(target, chunks, lambda done: progress(done, total))
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise _network_error(exc) from exc


def _write(target: Path, chunks: Iterator[bytes], progress: Callable[[int], None]) -> None:
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    try:
        with os.fdopen(os.open(target, flags, 0o600), "wb") as handle:
            done = 0
            for chunk in chunks:  # network problems arrive as UpdateError, not OSError
                handle.write(chunk)
                done += len(chunk)
                progress(done)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        raise write_problem(exc) from exc
