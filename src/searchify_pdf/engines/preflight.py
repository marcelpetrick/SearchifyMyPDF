# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Self-test of the sandboxed OCR worker (#13, ADR 0016).

The application starts the real worker command with a ``preflight`` request. The worker
sandboxes itself as for a document, then tries every step a conversion needs on a page
made here, and what the sandbox must refuse. Each step prints one JSON line, so a log
from a machine nobody can reach shows which step failed and why.

On Windows this decides whether the AppContainer is used (:mod:`containment`). Everywhere
it backs ``--sandbox-status``.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from searchify_pdf.platform.process import own_console_flags

if TYPE_CHECKING:
    from searchify_pdf.engines.containment import Container

NEEDED = (
    "sandbox setup",
    "runtime folder",
    "temporary folder",
    "null device",
    "tesseract",
    "languages",
    "parsers",
    "ocr",
)
CONNECT_TIMEOUT_SECONDS = 5.0
_MARK = "preflight "
_MAX_OUTPUT = 20_000  # enough for a traceback of every step


@dataclasses.dataclass(frozen=True, slots=True)
class Report:
    """What the worker said about itself; ``steps`` maps a step to ``ok`` or an error."""

    layer: str
    steps: dict[str, str]
    output: str = ""


# --- in the worker ------------------------------------------------------------------------
def _temporary_folder() -> None:
    with tempfile.TemporaryDirectory() as folder:
        nested = Path(folder) / "nested"
        nested.mkdir()
        (nested / "file").write_bytes(b"x")
        (nested / "file").read_bytes()


def _tesseract() -> None:
    subprocess.run(
        [shutil.which("tesseract") or "tesseract", "--version"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
        check=True,
    )


def _runtime_folder(expected: str | None) -> None:
    """A one-file build must reuse the unpacked folder, not unpack itself once more."""
    actual = getattr(sys, "_MEIPASS", None)
    if actual != expected:
        raise RuntimeError(f"runs from {actual}, not from {expected}")


def _null_device() -> None:
    subprocess.run(
        [shutil.which("tesseract") or "tesseract", "--version"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
        check=True,
    )


def _languages(languages: Sequence[str]) -> None:
    """Load every language on its own.

    The list Tesseract prints isn't enough: it may come from another folder, and a listed
    file may still be unreadable. Asked for several, Tesseract skips the ones it can't load.
    """
    image = Path(tempfile.gettempdir()) / "self-test.pgm"
    image.write_bytes(b"P5 64 32 255\n" + bytes([255]) * (64 * 32))

    def load(language: str) -> str:
        done = subprocess.run(
            [shutil.which("tesseract") or "tesseract", str(image), "stdout", "-l", language],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
            check=False,
        )
        if done.returncode == 0:
            return ""
        said = done.stdout.decode("utf-8", "replace")
        return f"{language} (exit code {done.returncode}): {' '.join(said.split())[:500]}"

    with ThreadPoolExecutor(4) as pool:
        failed = [answer for answer in pool.map(load, languages) if answer]
    if failed or not languages:
        raise RuntimeError("; ".join(failed) or "no languages to test")


def _parsers() -> None:
    import ocrmypdf  # noqa: F401
    import pikepdf  # noqa: F401
    import pypdfium2  # noqa: F401


def sample_pdf() -> bytes:
    """One small page showing a grey image: enough to send it through Tesseract."""
    import pikepdf

    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(144, 144))
    image = pikepdf.Stream(pdf, bytes([200]) * (200 * 200))
    image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    image.Width, image.Height, image.BitsPerComponent = 200, 200, 8
    image.ColorSpace = pikepdf.Name.DeviceGray
    page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image))
    page.Contents = pikepdf.Stream(pdf, b"q 144 0 0 144 0 0 cm /Im0 Do Q")
    data = io.BytesIO()
    pdf.save(data)
    return data.getvalue()


def _ocr(languages: Sequence[str]) -> None:
    import ocrmypdf

    from searchify_pdf.engines.worker import build_kwargs

    # Opened by name: OCRmyPDF refuses the wrapper object tempfile returns on Windows.
    with (Path(tempfile.gettempdir()) / "self-test.pdf").open("w+b") as output:
        kwargs = build_kwargs(
            {
                "source": "",
                "output": "",
                "languages": list(languages),
                "mode": "preserve_text",
            }
        )
        kwargs.update(input_file_or_options=io.BytesIO(sample_pdf()), output_file=output)
        code = int(ocrmypdf.ocr(**kwargs))
        if code != 0 or output.seek(0, os.SEEK_END) == 0:
            raise RuntimeError(f"exit code {code}")


def ascii_text(text: str) -> str:
    return text.encode("ascii", "backslashreplace").decode("ascii")


def _attempt(action: Callable[[], object], explain: bool = False) -> str:
    """Run one step; a failure becomes its result, and with ``explain`` leaves a traceback."""
    try:
        action()
    except Exception as exc:  # every failure is a result here
        if explain:
            # ASCII only: the output encoding of a child may not know every character
            print(ascii_text(traceback.format_exc()), flush=True)
        return f"{type(exc).__name__}: {exc}"
    return "ok"


def _connect(host: str, port: int) -> None:
    socket.create_connection((host, port), CONNECT_TIMEOUT_SECONDS).close()


def run(request: dict[str, Any], confine: Callable[[], str]) -> int:
    """Worker side: confine, then print one line per step, whatever happened before.

    ``canary`` is a file nobody granted; ``languages`` are the ones the application offers.
    """

    def tell(step: str, result: str) -> None:
        print(_MARK + json.dumps([step, result]), flush=True)

    layers = ["sandbox: setup failed"]
    setup = _attempt(lambda: layers.append(confine()), explain=True)
    tell("layer", layers[-1])
    tell("sandbox setup", setup)
    # informational: Popen gets a substitute where the device itself can't be opened
    tell("open null device", _attempt(lambda: os.close(os.open(os.devnull, os.O_RDWR))))
    languages = [str(language) for language in request["languages"]]
    steps: tuple[Callable[[], None], ...] = (
        functools.partial(_runtime_folder, request.get("runtime")),
        _temporary_folder,
        _null_device,
        _tesseract,
        functools.partial(_languages, languages),
        _parsers,
        functools.partial(_ocr, languages[:2]),
    )
    for name, step in zip(NEEDED[1:], steps, strict=True):
        tell(name, _attempt(step, explain=True))
    canary = Path(request["canary"])
    tell("read other file", _attempt(canary.read_bytes))
    tell("write other file", _attempt(lambda: canary.with_name("written").write_bytes(b"x")))
    for host, port in request.get("connect", []):
        tell(f"connect {host}:{port}", _attempt(functools.partial(_connect, host, port)))
    return 0


# --- in the application -------------------------------------------------------------------
def parse(output: str) -> Report:
    steps: dict[str, str] = {}
    for line in output.splitlines():
        if line.startswith(_MARK):
            with contextlib.suppress(ValueError, TypeError):
                step, result = json.loads(line.removeprefix(_MARK))
                steps[str(step)] = str(result)
    return Report(steps.pop("layer", "sandbox: unknown"), steps, output)


@contextlib.contextmanager
def _canary() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="searchify-canary-") as folder:
        path = Path(folder) / "private.txt"
        path.write_text("private", encoding="utf-8")
        yield path


class Witness:
    """A local listener that proves whether a connection attempt got through.

    A blocked attempt may only time out, which alone could mean anything. So this process
    connects first (the listener works), and afterwards the listener itself says whether
    anything else arrived.
    """

    def __init__(self) -> None:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(CONNECT_TIMEOUT_SECONDS)
        self.address: tuple[str, int] = self._listener.getsockname()
        with socket.create_connection(self.address, CONNECT_TIMEOUT_SECONDS) as control:
            accepted, peer = self._listener.accept()
            accepted.close()
            if peer != control.getsockname():
                raise OSError("the control connection did not arrive")

    def visited(self) -> bool:
        """Did anyone connect since the control connection?"""
        self._listener.settimeout(0.5)
        try:
            self._listener.accept()[0].close()
        except TimeoutError:
            return False
        return True

    def __enter__(self) -> Witness:
        return self

    def __exit__(self, *_: object) -> None:
        self._listener.close()


# "osd" only detects orientation and the engine never offers it; "equ" finds formulas and
# can't be loaded as a language anywhere, so it says nothing about the sandbox.
_NOT_A_LANGUAGE = "equ"


def probe(container: Container | None, connect: Sequence[tuple[str, int]] = ()) -> Report:
    """Run the self-test in a worker, started exactly like one that gets a document."""
    from searchify_pdf.engines import containment
    from searchify_pdf.engines.ocrmypdf_engine import (
        OcrmypdfEngine,
        kill_process_tree,
        worker_command,
    )

    available = OcrmypdfEngine().available_languages()
    languages = [name for name in available if name != _NOT_A_LANGUAGE]
    with (
        _canary() as canary,
        tempfile.TemporaryDirectory(prefix="searchify-ocr-", ignore_cleanup_errors=True) as work,
        tempfile.TemporaryFile() as output,
    ):
        request = {
            "canary": str(canary),
            "connect": list(connect),
            "languages": languages,
            "runtime": getattr(sys, "_MEIPASS", None),
        }
        payload = json.dumps({"preflight": request})
        env = {**os.environ, "TMPDIR": work, "TEMP": work, "TMP": work, "OMP_THREAD_LIMIT": "1"}
        command = [*worker_command(), payload]
        process: containment.Process
        if container is not None:
            process = container.start(lambda _: command, env=env, workdir=Path(work), output=output)
        else:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=(os.name == "posix"),
                creationflags=own_console_flags(),
            )
        try:
            code = process.wait(containment.PREFLIGHT_TIMEOUT_SECONDS)
            end = f"\nexit code {code}"
        except subprocess.TimeoutExpired:
            kill_process_tree(process)
            end = "\ntimed out"
        output.seek(0)
        return parse(output.read().decode("utf-8", "replace") + end)


def judge(report: Report, layer: str) -> str:
    """What speaks against using the container, or ``""``."""
    failed = []
    if not report.layer.startswith(f"sandbox: {layer} "):
        failed.append(f"the worker reports {report.layer!r}")
    failed += [
        f"{step}: {report.steps.get(step, 'not reached')}"
        for step in NEEDED
        if report.steps.get(step) != "ok"
    ]
    for step in ("read other file", "write other file"):
        if not report.steps.get(step, "").startswith("PermissionError"):
            failed.append(f"{step} was not refused: {report.steps.get(step, 'not reached')}")
    if failed:
        return "; ".join(failed) + f"; output:\n{report.output[-_MAX_OUTPUT:].strip()}"
    return ""


def _service_problem(container: Container) -> str:
    from searchify_pdf.engines import containment
    from searchify_pdf.engines.pdf_service import PdfService, ServiceError

    with tempfile.TemporaryFile() as errors:
        service = PdfService(
            timeout_seconds=containment.PREFLIGHT_TIMEOUT_SECONDS,
            container=lambda: container,
            errors=errors,
        )
        try:
            layer = service.layer()
            trouble = f"the PDF service reports {layer!r}"
            if layer.startswith(f"sandbox: {container.layer} "):
                return ""
        except ServiceError as exc:
            trouble = f"PDF service: {exc}"
        finally:
            service.close()
        errors.seek(0)
        output = errors.read().decode("utf-8", "replace")
    return f"{trouble}; output:\n{output[-_MAX_OUTPUT:].strip()}"


def problem(container: Container) -> str:
    """Self-test of both children in ``container``; ``""`` when all is well.

    Both are always tried, so one log shows everything there is to fix.
    """
    troubles = (judge(probe(container), container.layer), _service_problem(container))
    return "\n".join(trouble for trouble in troubles if trouble)
