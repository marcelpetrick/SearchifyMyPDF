# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Download of one OCR language pack, only when the user asked for it (ADR 0018).

HTTPS only, redirects included, verified against the operating system's certificate store
like the update check (ADR 0014). The request carries a generic client name and nothing
else. At most the catalogued size is read, into memory: nothing touches the disk here,
and the caller verifies the checksum before it publishes the file.
"""

from __future__ import annotations

import http.client
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import IO

from searchify_pdf import APP_ID, __version__
from searchify_pdf.domain.languages import Catalog, PackError
from searchify_pdf.platform.updates import TIMEOUT_SECONDS, tls_context

CHUNK_BYTES = 64 * 1024

Progress = Callable[[int, int], None]  # bytes received, bytes expected
Opener = Callable[[urllib.request.Request], IO[bytes]]


class HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """GitHub redirects to its file host; never follow a redirect to plain HTTP."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if not newurl.startswith("https://"):
            raise urllib.error.URLError("redirect to an insecure address refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(request: urllib.request.Request) -> IO[bytes]:
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=tls_context()), HttpsOnlyRedirects()
    )
    response: IO[bytes] = opener.open(request, timeout=TIMEOUT_SECONDS)
    return response


def download(
    catalog: Catalog,
    code: str,
    cancel: threading.Event,
    progress: Progress = lambda _done, _total: None,
    opener: Opener = open_https,
) -> bytes:
    """The bytes of pack ``code``; :class:`PackError` when cancelled or failed."""
    pack = catalog.pack(code)
    scheme, _, location = catalog.url(pack).partition("://")
    if scheme != "https":
        raise PackError("download_failed", "not an https address")
    request = urllib.request.Request(
        f"https://{location}", headers={"User-Agent": f"{APP_ID}/{__version__}"}
    )
    data = bytearray()
    try:
        with opener(request) as response:
            while not cancel.is_set():
                chunk = response.read(CHUNK_BYTES)
                if not chunk:
                    break
                data += chunk
                if len(data) > pack.size:
                    raise PackError("checksum_mismatch", code)
                progress(len(data), pack.size)
    except (OSError, http.client.HTTPException) as exc:
        cause: object = exc
        if isinstance(exc, urllib.error.URLError) and not isinstance(exc, urllib.error.HTTPError):
            cause = exc.reason
        raise PackError("download_failed", str(cause) or type(cause).__name__) from exc
    if cancel.is_set():
        raise PackError("cancelled")
    if len(data) < pack.size:  # a lost connection looks like the end of the file
        raise PackError("download_failed", f"{len(data)} of {pack.size} bytes")
    return bytes(data)
