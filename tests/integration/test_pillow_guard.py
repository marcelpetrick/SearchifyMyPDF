# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""``ImageMath`` (CVE-2026-137940) stays unimportable in both real parser processes."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from searchify_pdf.engines import pdf_service
from searchify_pdf.engines.pillow_guard import BLOCKED_MODULES
from tests import synthetic
from tests.textutil import all_text, contains_words

# Reports at process exit, after the real work, which of the modules can be imported.
PROBE = f"""
import atexit, importlib, runpy, sys

def probe():
    for name in {BLOCKED_MODULES!r}:
        try:
            importlib.import_module(name)
        except ImportError:
            print("blocked", name, file=sys.stderr, flush=True)
        else:
            print("importable", name, file=sys.stderr, flush=True)

atexit.register(probe)
"""


def _child(module: str, *args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    code = PROBE + f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)"
    # As in the application, the process gets a folder of its own: on Windows the sandbox
    # labels it Low, and everything created in the shared one later would inherit that.
    with tempfile.TemporaryDirectory(prefix="searchify-") as private:
        return subprocess.run(
            [sys.executable, "-c", code, *args],
            input=stdin,
            capture_output=True,
            timeout=300,
            env={**os.environ, **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), private)},
        )


def _assert_blocked(stderr: bytes) -> None:
    lines = stderr.decode("utf-8", "replace").splitlines()
    assert [line for line in lines if line.startswith(("blocked ", "importable "))] == [
        f"blocked {name}" for name in BLOCKED_MODULES
    ]


def test_probe_sees_the_modules_in_an_unguarded_process() -> None:
    done = subprocess.run(
        [sys.executable, "-c", PROBE], capture_output=True, timeout=120, check=True
    )
    for name in BLOCKED_MODULES:
        assert f"importable {name}".encode() in done.stderr


@pytest.mark.ocr
def test_ocr_worker_recognizes_text_without_image_math(tmp_path: Path) -> None:
    source = synthetic.scanned_pdf(tmp_path / "in.pdf")
    request = {
        "source": str(source),
        "output": str(tmp_path / "out.pdf"),
        "languages": ["eng"],
        "mode": "preserve_text",
        "deskew": True,
        "rotate_pages": True,
    }
    done = _child("searchify_pdf.engines.worker", json.dumps(request))
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert contains_words(all_text(tmp_path / "out.pdf"), ["invoice"])
    _assert_blocked(done.stderr)


def test_pdf_service_renders_without_image_math(tmp_path: Path) -> None:
    pdf = synthetic.scanned_pdf(tmp_path / "in.pdf").read_bytes()
    requests = io.BytesIO()
    pdf_service.write_frame(requests, {"op": "inspect", "args": {"password": ""}}, [pdf])
    pdf_service.write_frame(
        requests, {"op": "render", "args": {"password": "", "pages": [0], "dpi": 72}}, [pdf]
    )
    done = _child("searchify_pdf.engines.pdf_service", stdin=requests.getvalue())
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    answers = io.BytesIO(done.stdout)
    assert pdf_service.read_frame(answers)[0]["result"]["value"]["page_count"] == 1
    header, images = pdf_service.read_frame(answers)
    assert header["ok"] is True
    assert images[0].startswith(b"\x89PNG")
    _assert_blocked(done.stderr)
