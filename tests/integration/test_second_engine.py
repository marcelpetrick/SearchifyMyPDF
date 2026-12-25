# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""A second, test-only engine runs through the unchanged workflow and CLI (#5, ADR 0020).

It has its own languages, no redo and no text checker, and it runs in the real sandboxed
worker with Tesseract out of reach.
"""

from __future__ import annotations

import io
import shutil
import sys
import threading
from pathlib import Path

import pytest

from searchify_pdf.application.workflow import BatchRunner
from searchify_pdf.cli import main as cli
from searchify_pdf.domain.jobs import JobResult, Outcome, Reason
from searchify_pdf.domain.settings import ExistingTextPolicy, Settings
from searchify_pdf.engines.base import (
    EngineCapabilities,
    EngineRequest,
    EngineResult,
    OcrEngine,
    OcrMode,
    TextChecker,
)
from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine
from searchify_pdf.engines.pdf_inspect import has_marker
from tests import synthetic
from tests.fakes import YES, ScriptedDecisions
from tests.fixed_text_plugin import ENGINE_NAME, WORDS
from tests.textutil import all_text, contains_words, page_texts, sha256

ROOT = Path(__file__).resolve().parents[2]


def _command(plugin: str) -> list[str]:
    script = (
        "import sys; from searchify_pdf.engines.worker import main; "
        f"raise SystemExit(main(sys.argv[1:], plugins=[{plugin!r}], ocr_engine={ENGINE_NAME!r}))"
    )
    return [sys.executable, "-c", script]


class FixedTextEngine:
    name = ENGINE_NAME

    def __init__(self, plugin: str = "tests.fixed_text_plugin") -> None:
        self._runner = OcrmypdfEngine(command=lambda: _command(plugin))

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities("Fixed text 1", "1", ("deu", "eng"), ("deu", "eng"), False, False)

    def readiness_problem(self, languages: tuple[str, ...]) -> tuple[Reason, str] | None:
        missing = [
            lang for lang in languages if lang not in self.capabilities().available_languages
        ]
        return (Reason.ENGINE_MISSING, "+".join(missing)) if missing else None

    def text_checker(self, languages: tuple[str, ...]) -> TextChecker | None:
        return None

    def run(self, request: EngineRequest, cancel: threading.Event) -> EngineResult:
        if request.mode is OcrMode.REDO_OCR:
            return EngineResult(False, Reason.REDO_UNSUPPORTED)
        return self._runner.run(request, cancel)


@pytest.fixture(autouse=True)
def _without_tesseract(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.chdir(ROOT)  # the worker imports the plugin from the repository
    assert shutil.which("tesseract") is None


def _run(
    source: Path, settings: Settings | None = None, engine: OcrEngine | None = None
) -> JobResult:
    runner = BatchRunner(
        settings or Settings(),
        engine or FixedTextEngine(),
        decisions=ScriptedDecisions(text=[YES]),
        version="t",
    )
    return runner.run([source]).results[0]


def test_converts_through_the_unchanged_workflow(tmp_path: Path) -> None:
    source = synthetic.mixed_pdf(tmp_path / "doc.pdf")
    before = sha256(source)
    result = _run(source)
    assert result.outcome is Outcome.CONVERTED, result
    assert result.destination is not None and has_marker(result.destination)
    digital, scanned = page_texts(result.destination)
    assert contains_words(digital, ["Digital", "contract"]) and WORDS[0] not in digital
    assert scanned.split() == list(WORDS)  # its text, umlauts included, and nothing else
    assert sha256(source) == before


def test_converts_through_the_unchanged_command_line(tmp_path: Path) -> None:
    source = synthetic.scanned_pdf(tmp_path / "doc.pdf")
    out = io.StringIO()
    code = cli.main(
        ["--cli", "--non-interactive", str(source)],
        stdin=io.StringIO(),
        stdout=out,
        engine_factory=FixedTextEngine,
    )
    assert code == cli.EXIT_OK, out.getvalue()
    assert contains_words(all_text(tmp_path / "doc_searchable.pdf"), WORDS)


def test_limits_of_the_engine_become_reasons(tmp_path: Path) -> None:
    unknown_language = _run(
        synthetic.scanned_pdf(tmp_path / "a.pdf"), Settings(ocr_languages=("deu", "fra"))
    )
    assert (unknown_language.reason, unknown_language.detail) == (Reason.ENGINE_MISSING, "fra")
    # "Ask me" offers no quality estimate without a text checker; replacing is refused.
    redo = _run(
        synthetic.ocr_layer_pdf(tmp_path / "b.pdf"),
        Settings(existing_text_policy=ExistingTextPolicy.ASK),
    )
    assert redo.reason is Reason.REDO_UNSUPPORTED
    assert not list(tmp_path.glob("*_searchable.pdf"))


def test_missing_plugin_is_reported_as_missing_engine(tmp_path: Path) -> None:
    result = _run(
        synthetic.scanned_pdf(tmp_path / "doc.pdf"), engine=FixedTextEngine("tests.not_there")
    )
    assert result.outcome is Outcome.FAILED and result.reason is Reason.ENGINE_MISSING
    assert "not_there" in result.detail
    assert not list(tmp_path.glob("*_searchable.pdf"))
