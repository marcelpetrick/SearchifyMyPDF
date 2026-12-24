# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Installing an update from the window (#2, ADR 0019), offscreen and without network."""

from __future__ import annotations

import gc
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMessageBox
from pytestqt.qtbot import QtBot

from searchify_pdf.domain.settings import UiLanguage
from searchify_pdf.platform.updates import RELEASES_PAGE, UpdateCheck, UpdateStatus
from searchify_pdf.storage.settings_repository import SettingsRepository
from searchify_pdf.ui.main_window import MainWindow
from searchify_pdf.updater.problems import UpdateError, UpdateProblem
from searchify_pdf.updater.service import SelfUpdater
from tests.fakes import FakeEngine

pytestmark = pytest.mark.ui
Std = QMessageBox.StandardButton
PAGE = f"{RELEASES_PAGE}/tag/v9.0.0"
NEWER = UpdateCheck(UpdateStatus.NEWER, "9.0.0", PAGE)


class FakeUpdater(SelfUpdater):
    def __init__(self) -> None:
        super().__init__(trusted_keys=())
        self.unavailable: UpdateProblem | None = None
        self.on_stage: Callable[[threading.Event], None] = lambda cancel: None
        self.on_install: Callable[[], None] = lambda: None
        self.calls: list[str] = []

    def problem(self) -> UpdateProblem | None:
        return self.unavailable

    def stage(self, version: str, *, progress: Any = None, cancel: Any = None) -> None:
        self.calls.append(f"stage {version}")
        progress(1, 0)  # unknown size: no percentage
        progress(50, 100)
        self.on_stage(cancel)

    def install(self, arguments: Sequence[str] = ()) -> None:
        self.calls.append("install")
        self.on_install()

    def discard(self) -> None:
        self.calls.append("discard")


class Harness:
    def __init__(self, qtbot: QtBot, home: Path) -> None:
        self.qtbot = qtbot
        self.window = MainWindow(SettingsRepository(home), FakeEngine)
        qtbot.addWidget(self.window)
        self.answers: list[QMessageBox.StandardButton] = []
        self.shown: list[str] = []
        self.opened: list[str] = []
        self.quits: list[bool] = []
        self.updater = FakeUpdater()
        self.window.message = self._message
        self.window.url_opener = self.opened.append
        self.installer = self.window.update_installer
        self.installer.updater_factory = lambda: self.updater
        self.installer.quit = lambda: self.quits.append(True)

    def _message(
        self, icon: Any, title: str, text: str, buttons: Any
    ) -> QMessageBox.StandardButton:
        self.shown.append(text)
        return self.answers.pop(0) if self.answers else Std.Ok

    def offer(self, *answers: QMessageBox.StandardButton) -> None:
        self.answers = list(answers)
        assert self.installer.offer(NEWER)

    def wait_until_stopped(self) -> None:
        self.qtbot.waitUntil(lambda: self.installer.updater is None)
        assert self.window.isEnabled() and not self.quits
        assert self.answers == []


@pytest.fixture
def harness(qtbot: QtBot, tmp_path: Path) -> Harness:
    return Harness(qtbot, tmp_path)


def test_confirmed_update_installs_and_quits(harness: Harness) -> None:
    window, release = harness.window, threading.Event()

    def slow_install() -> None:
        assert release.wait(10)

    harness.updater.on_install = slow_install
    harness.offer(Std.Yes)
    assert "9.0.0 is available" in harness.shown[0] and "Your settings are kept" in harness.shown[0]
    harness.qtbot.waitUntil(lambda: harness.installer.installing)
    assert not window.isEnabled()
    assert "Installing" in window.status_label.text()
    window.queue = [Path("late.pdf")]
    window.start()  # e.g. an "open file" event of the operating system
    assert not window.running
    event = QCloseEvent()
    QApplication.sendEvent(window, event)
    assert not event.isAccepted()  # closing waits for the swap
    release.set()
    harness.qtbot.waitUntil(lambda: harness.quits == [True])
    assert harness.updater.calls == ["stage 9.0.0", "install"]


def test_declined_offer_does_nothing(harness: Harness) -> None:
    harness.offer(Std.No)
    assert harness.updater.calls == [] and harness.opened == []


def test_unavailable_falls_back_to_the_release_page(harness: Harness) -> None:
    harness.updater.unavailable = UpdateProblem.NOT_CONFIGURED
    harness.answers = [Std.Yes]
    harness.window.update_checker = lambda: NEWER
    harness.window.check_for_updates()
    harness.qtbot.waitUntil(lambda: harness.opened == [PAGE])
    assert "Open the download page" in harness.shown[0] and harness.updater.calls == []


def test_available_update_is_offered_by_the_button(harness: Harness) -> None:
    harness.answers = [Std.No]
    harness.window.update_checker = lambda: NEWER
    harness.window.check_for_updates()
    harness.qtbot.waitUntil(lambda: len(harness.shown) == 1)
    assert "install it now" in harness.shown[0] and harness.opened == []


def test_failure_explains_and_offers_the_release_page(harness: Harness) -> None:
    def fail(cancel: threading.Event) -> None:
        raise UpdateError(UpdateProblem.BAD_SIGNATURE)

    harness.updater.on_stage = fail
    harness.offer(Std.Yes, Std.Yes)
    harness.wait_until_stopped()
    assert "signature" in harness.shown[-1] and harness.opened == [PAGE]
    assert harness.updater.calls == ["stage 9.0.0", "discard"]


def test_rollback_is_reported_in_german(harness: Harness) -> None:
    def fail() -> None:
        raise UpdateError(UpdateProblem.ROLLED_BACK, "exit code 3")

    harness.window.saved = harness.window.saved.with_changes(ui_language=UiLanguage.GERMAN)
    harness.window._load_form(harness.window.saved)
    harness.updater.on_install = fail
    harness.offer(Std.Yes, Std.No)
    harness.wait_until_stopped()
    assert "wiederhergestellt" in harness.shown[-1] and "exit code 3" in harness.shown[-1]
    assert harness.opened == [] and not harness.installer.installing


def test_cancel_during_the_download(harness: Harness) -> None:
    def wait(cancel: threading.Event) -> None:
        assert cancel.wait(10)

    harness.updater.on_stage = wait
    harness.offer(Std.Yes)
    assert harness.installer.dialog is not None
    harness.qtbot.waitUntil(
        lambda: harness.installer.dialog is not None and harness.installer.dialog.value() == 50
    )
    assert not harness.installer.offer(NEWER)  # one update at a time
    harness.installer.dialog.canceled.emit()
    harness.wait_until_stopped()
    harness.installer.progressed.emit(90)  # a late report is ignored
    assert harness.updater.calls == ["stage 9.0.0", "discard"] and len(harness.shown) == 1


def test_batch_started_during_the_download_wins(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.offer(Std.Yes, Std.No)
    monkeypatch.setattr(MainWindow, "running", property(lambda self: True))
    harness.wait_until_stopped()
    assert "being processed" in harness.shown[-1]
    assert not harness.installer.offer(NEWER)  # and no offer while it runs


@pytest.mark.parametrize(
    ("answer", "installs"), [(Std.Save, True), (Std.Discard, True), (Std.Cancel, False)]
)
def test_unsaved_settings_are_settled_first(
    harness: Harness, answer: QMessageBox.StandardButton, installs: bool
) -> None:
    harness.window.suffix_edit.setText("_ocr")
    assert harness.window.dirty
    harness.offer(Std.Yes, answer)
    if installs:
        harness.qtbot.waitUntil(lambda: harness.quits == [True])
    else:
        harness.wait_until_stopped()
    assert ("install" in harness.updater.calls) is installs
    saved = harness.window.repository.load().settings.output_suffix
    assert saved == ("_ocr" if answer == Std.Save else "_searchable")


def test_window_closed_during_the_download(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    reported = threading.Event()

    def gone(error: object) -> None:
        reported.set()
        raise RuntimeError("Signal source has been deleted")

    harness.installer._run(lambda: None, gone)
    assert reported.wait(10)


def test_discarded_windows_do_not_call_back_into_python(qtbot: QtBot, tmp_path: Path) -> None:
    """Qt still sends events while Python collects a window and has cleared its helper."""
    with qtbot.capture_exceptions() as exceptions:
        for _ in range(3):
            window = MainWindow(SettingsRepository(tmp_path), FakeEngine)
            window.show()
            del window
            gc.collect()
    assert exceptions == []
