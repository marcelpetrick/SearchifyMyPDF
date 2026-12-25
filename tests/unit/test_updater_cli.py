# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""``--update`` on the command line (#2, ADR 0019)."""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from searchify_pdf import __version__
from searchify_pdf.cli import main as cli
from searchify_pdf.i18n import MESSAGES
from searchify_pdf.platform.updates import RELEASES_PAGE, UpdateCheck, UpdateStatus
from searchify_pdf.updater import keys
from searchify_pdf.updater.problems import UpdateError, UpdateProblem
from searchify_pdf.updater.service import CONFIRM_FLAG, SelfUpdater

NEWER = UpdateCheck(UpdateStatus.NEWER, "9.0.0", f"{RELEASES_PAGE}/tag/v9.0.0")


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def _in_memory_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "is_terminal", lambda stream: isinstance(stream, Tty))


class FakeUpdater(SelfUpdater):
    def __init__(
        self, unavailable: UpdateProblem | None = None, error: UpdateError | None = None
    ) -> None:
        super().__init__(trusted_keys=())
        self.unavailable, self.error = unavailable, error
        self.calls: list[object] = []

    def problem(self) -> UpdateProblem | None:
        return self.unavailable

    def stage(self, version: str, **_: object) -> None:
        self.calls.append(version)

    def install(self, arguments: Sequence[str] = ()) -> None:
        self.calls.append(list(arguments))
        if self.error is not None:
            raise self.error


def run(
    updater: SelfUpdater | None, *argv: str, stdin: io.StringIO, result: UpdateCheck = NEWER
) -> tuple[int, str]:
    out = io.StringIO()
    factory: Callable[[], SelfUpdater] = SelfUpdater if updater is None else lambda: updater
    code = cli.main(
        ["--update", *argv],
        stdin=stdin,
        stdout=out,
        update_checker=lambda: result,
        updater_factory=factory,
    )
    return code, out.getvalue()


def test_confirmed_update(tmp_path: Path) -> None:
    updater = FakeUpdater()
    code, out = run(updater, stdin=Tty("y\n"))
    assert code == cli.EXIT_OK
    assert updater.calls == ["9.0.0", [CONFIRM_FLAG]]
    assert f"you have {__version__}" in out and "Searchify PDF 9.0.0 is installed" in out


def test_german_confirmation() -> None:
    updater = FakeUpdater()
    code, out = run(updater, "--ui-language", "de", stdin=Tty("Ja\n"))
    assert code == cli.EXIT_OK and "9.0.0 ist installiert" in out and "[j/N]" in out


@pytest.mark.parametrize("answer", ["n\n", "\n", ""])
def test_nothing_happens_without_a_yes(answer: str) -> None:
    updater = FakeUpdater()
    code, out = run(updater, stdin=Tty(answer))
    assert code == cli.EXIT_OK and "Update cancelled" in out and updater.calls == []


@pytest.mark.parametrize(
    ("argv", "stdin"), [((), io.StringIO("y\n")), (("--non-interactive",), Tty("y\n"))]
)
def test_never_without_a_terminal(argv: tuple[str, ...], stdin: io.StringIO) -> None:
    updater = FakeUpdater()
    code, out = run(updater, *argv, stdin=stdin)
    assert code == cli.EXIT_ACTION_REQUIRED and updater.calls == []
    assert "confirmation on a terminal" in out


def test_build_without_a_key_offers_only_the_release_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real updater without a built-in key: nothing beyond stage 1 happens."""
    monkeypatch.setattr(keys, "TRUSTED_KEYS", ())
    code, out = run(None, stdin=Tty("y\n"))
    assert code == cli.EXIT_FAILED
    assert NEWER.url in out and "cannot install updates itself" in out


def test_nothing_newer() -> None:
    updater = FakeUpdater()
    current = UpdateCheck(UpdateStatus.CURRENT, "0.1.0")
    code, out = run(updater, stdin=Tty("y\n"), result=current)
    assert code == cli.EXIT_OK and "is the latest version" in out
    failed = UpdateCheck(UpdateStatus.FAILED, error="offline")
    code, out = run(updater, stdin=Tty("y\n"), result=failed)
    assert code == cli.EXIT_FAILED and "offline" in out and updater.calls == []


@pytest.mark.parametrize("detail", ["", "exit code 3"])
def test_failed_update(detail: str) -> None:
    updater = FakeUpdater(error=UpdateError(UpdateProblem.ROLLED_BACK, detail))
    code, out = run(updater, stdin=Tty("yes\n"))
    assert code == cli.EXIT_FAILED and "previous version was restored" in out
    assert out.endswith("restored.\n" if not detail else "  exit code 3\n")


def test_starts_confirm_themselves(monkeypatch: pytest.MonkeyPatch) -> None:
    confirmed: list[bool] = []
    monkeypatch.setattr(cli, "confirm_current_start", lambda: confirmed.append(True))
    assert cli.main([CONFIRM_FLAG], stdout=io.StringIO()) == cli.EXIT_OK
    assert confirmed == [True]
    assert cli.main(["--cli"], stdout=io.StringIO()) == cli.EXIT_USAGE  # no paths given
    assert confirmed == [True, True]
    launched = cli.main(["--gui"], stdout=io.StringIO(), gui_launcher=lambda *_: 0)
    assert launched == 0 and confirmed == [True, True]  # the window confirms when shown


def test_leftovers_of_an_interrupted_update_are_settled_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Otherwise ``--update`` would mistake them for a new version that still starts."""
    updater = FakeUpdater()
    monkeypatch.setattr(cli, "confirm_current_start", lambda: updater.calls.append("settled"))
    code, _ = run(updater, stdin=Tty("y\n"))
    assert code == cli.EXIT_OK
    assert updater.calls == ["settled", "9.0.0", [CONFIRM_FLAG]]


def test_every_problem_has_a_text() -> None:
    assert [p for p in UpdateProblem if f"update.problem.{p.value}" not in MESSAGES] == []
