# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Engine worker process: runs exactly one OCRmyPDF conversion and exits.

Invoked as ``python -m searchify_pdf.engines.worker '<json>'`` from source installs and
as ``searchify-pdf --searchify-engine-worker '<json>'`` from the frozen application, so
the packaged GUI is never relaunched by accident (VISION §9). The exit code is the
OCRmyPDF exit code; diagnostics go to stderr.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import IO, Any, cast

from searchify_pdf.engines import page_languages
from searchify_pdf.engines.pillow_guard import block_image_math

WORKER_FLAG = "--searchify-engine-worker"
MISSING_DEPENDENCY = 3  # OCRmyPDF's "missing dependency"
OTHER_ERROR = 15
PERMISSION_ERROR = 5  # OCRmyPDF's "file access error"


def build_kwargs(request: dict[str, Any]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "input_file_or_options": request["source"],
        "output_file": request["output"],
        "language": list(request["languages"]),
        "output_type": "pdf",  # ordinary searchable PDF; no Ghostscript/PDF-A needed
        "progress_bar": False,
        "jobs": max(1, int(request.get("page_jobs", 1))),
        "rotate_pages": bool(request.get("rotate_pages", False)),
        # Page workers as threads: Tesseract runs as its own process anyway, and the
        # frozen app then never depends on multiprocessing re-spawning the executable.
        "use_threads": True,
    }
    if request["mode"] == "redo_ocr":
        kwargs["redo_ocr"] = True
    else:
        kwargs["skip_text"] = True
        kwargs["deskew"] = bool(request.get("deskew", False))
    if request.get("detect_languages", False):
        kwargs["sidecar"] = Path(tempfile.gettempdir()) / page_languages.SIDECAR
    return kwargs


def _coverage_data_dirs() -> list[Path]:
    """The test suite measures workers with coverage.py; let it save its data file.

    Never applies to the shipped application, which does not include coverage.py.
    """
    coverage = sys.modules.get("coverage")
    current = coverage.Coverage.current() if coverage is not None else None
    if current is None:
        return []
    return [Path(current.config.data_file).resolve().parent]


def confine(*sources: Path) -> str:
    """Sandbox this worker before it parses anything (#13, ADR 0016).

    Writable: only the private temporary folder the engine gave this worker
    (``TMPDIR``); the output is written through a handle opened before (see
    :func:`main`). Readable on top of that: the runtime
    (:func:`sandbox.runtime_read_dirs`) and the sources. Returns what is active.
    """
    from searchify_pdf.engines import sandbox

    # Work inside the private folder: the user's working directory may not be readable
    # once sandboxed (macOS refuses even getcwd() then).
    os.chdir(tempfile.gettempdir())
    writable = [Path(tempfile.gettempdir()), *_coverage_data_dirs()]
    # /dev/null: subprocess opens it read-write for helpers such as the JBIG2 decoder
    report = sandbox.apply(
        writable,
        [Path(os.devnull)],
        readable_dirs=sandbox.child_read_dirs(),
        readable_files=list(sources),
    )
    if report.container:
        sandbox.adapt_to_container()
    print(report.describe(), file=sys.stderr, flush=True)
    return report.describe()


def open_inherited(handle: int, mode: str) -> IO[bytes]:
    """A file the application opened and passed on: a handle on Windows, else a descriptor."""
    if os.name == "nt":
        flags = os.O_RDONLY if mode == "rb" else os.O_RDWR
        flags |= getattr(os, "O_BINARY", 0)
        handle = importlib.import_module("msvcrt").open_osfhandle(handle, flags)
    return cast(IO[bytes], os.fdopen(handle, mode))


def main(argv: list[str], *, plugins: Sequence[str] = (), ocr_engine: str = "auto") -> int:
    """Convert one document; returns the exit code.

    ``plugins`` (importable OCRmyPDF plugin modules) and ``ocr_engine`` (OCRmyPDF's name of
    the recognizer) let another engine use this sandboxed worker (ADR 0020). They come from
    the code that starts the worker, never from the request.
    """
    block_image_math()  # before anything imports Pillow
    if len(argv) != 1:
        print("usage: worker '<json request>'", file=sys.stderr)
        return 1
    try:
        request = json.loads(argv[0])
        if "preflight" in request:
            from searchify_pdf.engines import preflight

            return preflight.run(request["preflight"], confine)
        for key in ("source", "output"):  # the sandboxed worker runs in its temp folder
            request[key] = str(Path(request[key]).absolute())
        kwargs = build_kwargs(request)
        handles = [int(handle) for handle in request.get("handles", [])]
    except (ValueError, KeyError, TypeError) as exc:
        print(f"invalid worker request: {exc}", file=sys.stderr)
        return 1
    try:
        for plugin in plugins:  # before the sandbox: it may not be readable afterwards
            importlib.import_module(plugin)
    except ImportError as exc:
        print(f"cannot load the engine plugin: {exc}", file=sys.stderr)
        return MISSING_DEPENDENCY
    try:
        # Opened before the sandbox: OCRmyPDF writes through this handle, so the worker
        # needs no rights on the destination folder (on Windows, OCRmyPDF would otherwise
        # try to create a temporary file beside the output there).
        # In an AppContainer not even that is allowed: there the application passes on both
        # files as open handles.
        if handles:
            source_handle, output_handle = handles
            source = open_inherited(source_handle, "rb")
            kwargs["input_file_or_options"] = source
            output = open_inherited(output_handle, "w+b")
        else:
            output = Path(request["output"]).open("w+b")  # noqa: SIM115 - closed after OCR
    except OSError as exc:
        print(f"cannot open the output: {exc}", file=sys.stderr)
        return PERMISSION_ERROR
    kwargs.update(output_file=output, ocr_engine=ocr_engine, plugins=list(plugins))
    confine(*([] if handles else [Path(request["source"])]))
    import ocrmypdf
    from ocrmypdf.exceptions import ExitCodeException

    try:
        with output:
            code = int(ocrmypdf.ocr(**kwargs))
        if "sidecar" in kwargs:
            page_languages.record(kwargs["sidecar"].parent)
        return code
    except ExitCodeException as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return int(exc.exit_code)
    except Exception as exc:  # report anything else as a failure, never crash silently
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return OTHER_ERROR


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
