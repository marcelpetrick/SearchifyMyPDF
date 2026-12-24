# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The password is right, but the unlocked PDF turns out to be unusable.

The real reason must be reported at once: no "wrong password", no further attempts.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path

import pytest

from searchify_pdf.application import workflow
from searchify_pdf.application.workflow import BatchRunner, Choice, PasswordAnswer
from searchify_pdf.cli import main as cli
from searchify_pdf.domain.jobs import Outcome, Reason
from searchify_pdf.domain.settings import Settings
from searchify_pdf.engines.pdf_inspect import PdfInfo, PdfInspectionError
from tests.fakes import FakeEngine, ScriptedDecisions


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "in" / "locked.pdf"
    path.parent.mkdir()
    path.write_bytes(b"%PDF-1.7 locked")
    return path


def inspection(tried: list[str]) -> Callable[..., PdfInfo]:
    """Needs a password; every password but "wrong" unlocks a damaged document."""

    def inspect(path: Path, password: str = "") -> PdfInfo:
        tried.append(password)
        if password == "":
            raise PdfInspectionError(Reason.PASSWORD_REQUIRED)
        if password == "wrong":
            raise PdfInspectionError(Reason.WRONG_PASSWORD)
        raise PdfInspectionError(Reason.INVALID_PDF, "damaged page tree")

    return inspect


class OnePassword(ScriptedDecisions):
    def password(self, source: Path, retry: bool) -> PasswordAnswer:
        self.asked.append(("password", source))
        return PasswordAnswer(Choice.YES, "typed")


@pytest.mark.parametrize(
    ("known", "tried", "questions"),
    [(("wrong", "right", "unused"), ["", "wrong", "right"], 0), ((), ["", "typed"], 1)],
)
def test_batch_reports_the_real_reason(
    source: Path,
    monkeypatch: pytest.MonkeyPatch,
    known: tuple[str, ...],
    tried: list[str],
    questions: int,
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(workflow, "inspect_pdf", inspection(seen))
    decisions = OnePassword()
    runner = BatchRunner(Settings(), FakeEngine(), decisions=decisions, passwords=known)
    [result] = runner.run([source]).results
    assert (result.outcome, result.reason) == (Outcome.FAILED, Reason.INVALID_PDF)
    assert result.detail == "damaged page tree"
    assert seen == tried and len(decisions.asked) == questions


def test_check_text_reports_the_real_reason_and_omitted_files(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(cli, "inspect_pdf", inspection(seen))
    missing = tmp_path / "missing.pdf"
    out = io.StringIO()
    code = cli.check_text(Settings(), [source, missing], FakeEngine(), ["right", "unused"], out)
    first, second = out.getvalue().splitlines()
    assert code == cli.EXIT_OK and seen == ["", "right"]
    assert first == f"{source}: {cli.tr('reason.invalid_pdf')}"
    assert second.startswith(f"{missing}: ")
