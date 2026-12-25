# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""OCRmyPDF + Tesseract adapter.

Each conversion runs in its own child process (own session / process group) so that
cancellation and timeouts terminate OCRmyPDF *and* its Tesseract children cleanly
(ADR 0003). The adapter maps OCRmyPDF exit codes to stable reason codes.

Existing-text handling (VISION §4.1):

* ``PRESERVE_TEXT`` → ``--skip-text``: pages with text are kept as they are, image-only
  pages are OCRed. Mixed pages (digital text plus scanned regions) are treated as text
  pages, i.e. kept unchanged — a documented limitation.
* ``REDO_OCR`` → ``--redo-ocr``: replaces the previous invisible OCR layer while keeping
  visible and vector content. It never falls back to ``--force-ocr`` rasterization.
  Deskew is incompatible with redo and is dropped with a visible note.
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO

import psutil

from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.languages import PackError
from searchify_pdf.engines import containment
from searchify_pdf.engines.base import (
    EngineCapabilities,
    EngineRequest,
    EngineResult,
    LanguagePacks,
    OcrMode,
    TextChecker,
)
from searchify_pdf.engines.language_data import BaseData, build_folder
from searchify_pdf.engines.page_languages import read_result
from searchify_pdf.engines.win32_container import ContainerError
from searchify_pdf.engines.worker import WORKER_FLAG
from searchify_pdf.platform.process import own_console_flags
from searchify_pdf.storage.atomic import classify_os_error

_log = logging.getLogger(__name__)

EXIT_REASONS: dict[int, Reason] = {
    1: Reason.ENGINE_FAILED,  # bad arguments
    2: Reason.INVALID_PDF,  # input file
    3: Reason.ENGINE_MISSING,  # missing dependency
    4: Reason.VALIDATION_FAILED,  # invalid output pdf
    5: Reason.PERMISSION_DENIED,  # file access error
    7: Reason.ENGINE_FAILED,  # child process error
    8: Reason.ENCRYPTED,
    9: Reason.ENGINE_FAILED,  # invalid config
    15: Reason.ENGINE_FAILED,
    130: Reason.CANCELLED,
}
POLL_SECONDS = 0.1
TERMINATE_GRACE_SECONDS = 3.0
MAX_DETAIL_CHARS = 2000
TESSDATA_ENV = "TESSDATA_PREFIX"
_LIST_HEADER = re.compile(r'in "(.+)" \(\d+\)')  # List of available languages in "…" (3):


def recognition_order(languages: Sequence[str]) -> tuple[str, ...]:
    """The configured languages with English last.

    Tesseract tries the models in the given order. The English model has no umlauts, so
    with ``eng+deu`` it drops them on lines it attributes to English ("für" → "fur");
    ``deu+eng`` reads German text correctly without losing anything on English text
    (docs/benchmarks.md "Recognition quality", gated by tests/integration/test_ocr_quality.py).
    """
    return tuple(lang for lang in languages if lang != "eng") + tuple(
        lang for lang in languages if lang == "eng"
    )


def worker_command() -> list[str]:
    """Command prefix that starts an engine worker without relaunching the GUI."""
    if getattr(sys, "frozen", False):
        return [sys.executable, WORKER_FLAG]
    return [sys.executable, "-m", "searchify_pdf.engines.worker"]


def _signal_group(pid: int, signum: int) -> None:
    """Signal a worker's process group, but never for ``pid <= 1``.

    ``killpg(0, …)`` hits the caller's own group and ``killpg(1, …)`` can reach every
    process of the user.
    """
    if pid <= 1:
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signum)


def kill_process_tree(process: containment.Process) -> None:
    """Terminate the worker and all of its children; escalate to kill after a grace period."""
    if process.poll() is not None:
        return
    if os.name == "posix":
        _signal_group(process.pid, signal.SIGTERM)
        try:
            process.wait(TERMINATE_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            _signal_group(process.pid, signal.SIGKILL)
            process.wait()
        return
    try:  # pragma: no cover - exercised on Windows/macOS runners only
        if process.pid <= 1:
            return
        parent = psutil.Process(process.pid)
        procs = [*parent.children(recursive=True), parent]
    except psutil.NoSuchProcess:  # pragma: no cover
        return
    for proc in procs:  # pragma: no cover
        with contextlib.suppress(psutil.NoSuchProcess):
            proc.terminate()
    _, alive = psutil.wait_procs(procs, timeout=TERMINATE_GRACE_SECONDS)  # pragma: no cover
    for proc in alive:  # pragma: no cover
        with contextlib.suppress(psutil.NoSuchProcess):
            proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):  # pragma: no cover
        process.wait(TERMINATE_GRACE_SECONDS)  # reap: sets returncode, frees the handle


def _layer(output: str) -> str:
    """The line in which the worker said how it is confined."""
    lines = (line for line in output.splitlines() if line.startswith("sandbox: "))
    return next(lines, "sandbox: not reported")


class _CannotOpenError(Exception):
    """The application itself can't open the document or its copy."""

    def __init__(self, reason: Reason, error: OSError) -> None:
        super().__init__(str(error))
        self.reason = reason


def _open_for_worker(request: EngineRequest) -> tuple[IO[bytes], IO[bytes]]:
    try:
        source = request.source.open("rb")
    except FileNotFoundError as exc:
        raise _CannotOpenError(Reason.NOT_FOUND, exc) from exc
    except OSError as exc:
        raise _CannotOpenError(Reason.UNREADABLE, exc) from exc
    try:
        return source, request.output.open("w+b")
    except OSError as exc:
        source.close()
        raise _CannotOpenError(Reason.PERMISSION_DENIED, exc) from exc


class OcrmypdfEngine:
    name = "ocrmypdf"

    def __init__(
        self,
        *,
        command: Callable[[], list[str]] = worker_command,
        tesseract: str = "tesseract",
        clock: Callable[[], float] = time.monotonic,
        packs: LanguagePacks | None = None,
    ) -> None:
        self._packs = packs
        self._command = command
        self._tesseract = tesseract
        self._clock = clock

    @functools.cached_property
    def _tesseract_info(self) -> tuple[str, BaseData]:
        """Version and own language data (bundle or system) of the Tesseract in use."""
        nothing = BaseData(None, ())
        exe = shutil.which(self._tesseract)
        if exe is None:
            return "", nothing
        try:
            version = subprocess.run(
                [exe, "--version"], capture_output=True, text=True, timeout=30, check=False
            )
            langs = subprocess.run(
                [exe, "--list-langs"], capture_output=True, text=True, timeout=30, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return "", nothing
        first = (version.stdout or version.stderr).strip().splitlines()
        version_text = first[0].removeprefix("tesseract ").strip() if first else "unknown"
        languages = tuple(
            sorted(
                line.strip()
                for line in langs.stdout.splitlines()[1:]
                if line.strip() and line.strip() != "osd"
            )
        )
        header = _LIST_HEADER.search(langs.stdout)
        candidates = [os.environ.get(TESSDATA_ENV), header.group(1) if header else None]
        folder = next((Path(c) for c in candidates if c and Path(c).is_dir()), None)
        return version_text, BaseData(folder, languages)

    def _available_languages(self) -> tuple[str, ...]:
        installed = self._packs.installed() if self._packs else ()
        return tuple(sorted({*self._tesseract_info[1].languages, *installed}))

    def language_folder(
        self, languages: Sequence[str], parent: Path, *, orientation: bool = False
    ) -> Path | None:
        """A private copy of the needed models below ``parent``, if packs are involved."""
        if self._packs is None:
            return None
        base = self._tesseract_info[1]
        return build_folder(parent, languages, base, self._packs, orientation=orientation)

    def capabilities(self) -> EngineCapabilities:
        import ocrmypdf

        tess_version = self._tesseract_info[0]
        return EngineCapabilities(
            name=f"OCRmyPDF {ocrmypdf.__version__} / Tesseract {tess_version or 'missing'}",
            version=str(ocrmypdf.__version__),
            available_languages=self._available_languages(),
            builtin_languages=self._tesseract_info[1].languages,
            supports_redo=True,
            redo_supports_deskew=False,
        )

    def available_languages(self) -> tuple[str, ...]:
        """The languages Tesseract reports to the application."""
        return self._tesseract_info[1].languages

    def text_checker(self, languages: tuple[str, ...]) -> TextChecker:
        from searchify_pdf.engines.text_check import TesseractTextChecker

        return TesseractTextChecker(
            languages, tesseract=self._tesseract, language_folder=self.language_folder
        )

    def readiness_problem(self, languages: Sequence[str]) -> tuple[Reason, str] | None:
        if not self._tesseract_info[0]:
            return Reason.ENGINE_MISSING, "tesseract"
        available = self._available_languages()
        missing = [lang for lang in languages if lang not in available]
        if missing:
            return Reason.LANGUAGE_MISSING, "+".join(missing)
        return None

    def build_request_json(self, request: EngineRequest) -> tuple[str, tuple[Reason, ...]]:
        notes: tuple[Reason, ...] = ()
        deskew = request.deskew
        if request.mode is OcrMode.REDO_OCR and deskew:
            deskew = False
            notes = (Reason.DESKEW_DISABLED_FOR_REDO,)
        payload = {
            "source": str(request.source),
            "output": str(request.output),
            "languages": list(recognition_order(request.languages)),
            "mode": request.mode.value,
            "deskew": deskew,
            "rotate_pages": request.rotate_pages,
            "page_jobs": request.page_jobs,
            "detect_languages": request.detect_languages,
        }
        return json.dumps(payload), notes

    def _start(
        self, request: EngineRequest, payload: str, env: dict[str, str], log: IO[bytes]
    ) -> containment.Process:
        command = self._command()
        container = containment.active()
        if container is not None:
            # The container can't open user files, so the worker gets both as open handles.
            source, output = _open_for_worker(request)
            with source, output:
                try:
                    return container.start(
                        lambda handles: [
                            *command,
                            json.dumps({**json.loads(payload), "handles": handles}),
                        ],
                        env=env,
                        workdir=Path(env["TMPDIR"]),
                        output=log,
                        files=(source, output),
                    )
                except ContainerError as exc:
                    containment.launch_failed(container, exc)
        return subprocess.Popen(
            [*command, payload],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=(os.name == "posix"),
            creationflags=own_console_flags(),
        )

    def run(self, request: EngineRequest, cancel: threading.Event) -> EngineResult:
        payload, notes = self.build_request_json(request)
        env = dict(os.environ)
        env["OMP_THREAD_LIMIT"] = "1"  # Tesseract threads share the document budget
        # A private temporary folder per worker: the sandboxed worker may only write there
        # (and to its output file); removed here even after a hard kill.
        workdir = tempfile.TemporaryDirectory(prefix="searchify-ocr-", ignore_cleanup_errors=True)
        for name in ("TMPDIR", "TEMP", "TMP"):
            env[name] = workdir.name
        with workdir, tempfile.TemporaryFile() as log:
            try:
                tessdata = self.language_folder(
                    request.languages, Path(workdir.name), orientation=request.rotate_pages
                )
            except PackError as exc:
                missing = exc.code == "not_installed"
                reason = Reason.LANGUAGE_MISSING if missing else Reason.LANGUAGE_DAMAGED
                return EngineResult(False, reason, exc.detail, notes)
            except OSError as exc:
                full = classify_os_error(exc) == "disk_full"
                reason = Reason.DISK_FULL if full else Reason.WRITE_FAILED
                return EngineResult(False, reason, str(exc), notes)
            if tessdata is not None:
                env[TESSDATA_ENV] = str(tessdata)
            try:
                process = self._start(request, payload, env, log)
            except _CannotOpenError as exc:
                return EngineResult(False, exc.reason, str(exc), notes)
            except OSError as exc:
                return EngineResult(False, Reason.ENGINE_MISSING, str(exc), notes)
            _log.info("OCR worker %d started", process.pid)
            deadline = self._clock() + request.timeout_seconds
            outcome: Reason | None = None
            while process.poll() is None:
                if cancel.is_set():
                    outcome = Reason.CANCELLED
                elif self._clock() > deadline:
                    outcome = Reason.TIMEOUT
                if outcome is not None:
                    kill_process_tree(process)
                    break
                cancel.wait(POLL_SECONDS)
            log.seek(0)
            output = log.read().decode("utf-8", "replace")
            detail = output[-MAX_DETAIL_CHARS:].strip()
            languages = read_result(Path(workdir.name)) if request.detect_languages else ()
        if outcome is not None:
            return EngineResult(False, outcome, detail, notes)
        code = process.returncode
        _log.info("OCR worker %d ended with %s: %s", process.pid, code, _layer(output))
        if code == 0:
            return EngineResult(True, Reason.OK, "", notes, languages)
        reason = EXIT_REASONS.get(code, Reason.ENGINE_FAILED)
        if request.mode is OcrMode.REDO_OCR and reason in {
            Reason.ENGINE_FAILED,
            Reason.INVALID_PDF,
        }:
            reason = Reason.REDO_UNSUPPORTED
        if not isinstance(process, containment.ContainedProcess) and (
            hint := containment.lockout()
        ):
            detail = f"{hint}\n{detail}"
        return EngineResult(False, reason, f"exit code {code}: {detail}", notes)
