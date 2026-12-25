# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Offscreen UI tests (A07, A09, A11): drop/run/cancel, prompts, save/close, themes, i18n."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent, QFileOpenEvent, QImage
from PySide6.QtWidgets import QApplication, QMessageBox
from pytestqt.qtbot import QtBot

from searchify_pdf import __version__
from searchify_pdf.application.workflow import Choice, Decision
from searchify_pdf.domain.jobs import BatchSummary, JobResult, Outcome, Reason
from searchify_pdf.domain.settings import (
    ExistingOutputPolicy,
    Settings,
    Theme,
    UiLanguage,
    WorkerMode,
)
from searchify_pdf.platform.updates import RELEASES_PAGE, UpdateCheck, UpdateStatus
from searchify_pdf.storage.settings_location import Location, SettingsHome
from searchify_pdf.storage.settings_repository import SETTINGS_FILE_NAME, SettingsRepository
from searchify_pdf.ui import app as app_module
from searchify_pdf.ui import theme
from searchify_pdf.ui.batch_thread import BatchThread, GuiDecisions, _PromptBridge
from searchify_pdf.ui.main_window import FileOpenFilter, MainWindow
from tests import synthetic
from tests.fakes import FakeEngine

pytestmark = pytest.mark.ui
Std = QMessageBox.StandardButton


class Messages:
    """Scripted replacement for modal message boxes."""

    def __init__(self, *answers: QMessageBox.StandardButton) -> None:
        self.answers = list(answers)
        self.shown: list[str] = []

    def __call__(
        self, icon: Any, title: str, text: str, buttons: Any
    ) -> QMessageBox.StandardButton:
        self.shown.append(text)
        return self.answers.pop(0) if self.answers else Std.Ok


def make_window(
    qtbot: QtBot, home: Path, engine: FakeEngine | None = None, **kw: Any
) -> MainWindow:
    fake = engine or FakeEngine()
    window = MainWindow(SettingsRepository(home), lambda: fake, **kw)
    window.message = Messages()
    qtbot.addWidget(window)
    return window


def run_and_wait(qtbot: QtBot, window: MainWindow, timeout: int = 20000) -> None:
    window.start()
    qtbot.waitUntil(lambda: not window.running, timeout=timeout)


def test_opens_with_defaults_and_english(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    assert window.tabs.count() == 4
    assert window.tabs.tabText(0) == "Convert"
    assert not window.start_button.isEnabled() and not window.cancel_button.isEnabled()
    assert window.language_boxes["eng"].isChecked() and window.language_boxes["deu"].isChecked()
    assert window.output_policy_combo.currentData() == ExistingOutputPolicy.ASK.value
    assert not window.stats_box.isChecked()
    assert not window.dirty
    assert "Fake" in window.engine_label.text()
    assert window.components_table.rowCount() > 3
    assert "disabled" in window.stats_view.toPlainText() or "off" in window.stats_view.toPlainText()


def test_add_paths_dedup_and_clear(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    a = synthetic.scanned_pdf(tmp_path / "a.pdf")
    window.add_paths([a, a, tmp_path / "." / "a.pdf"])
    assert window.queue == [a] and window.table.rowCount() == 1
    assert window.start_button.isEnabled()
    window.file_picker = lambda: [str(a), ""]
    window.choose_files()
    window.folder_picker = lambda: ""
    window.choose_folder()
    window.folder_picker = lambda: str(tmp_path)
    window.choose_folder()
    assert window.queue == [a, tmp_path]
    window.clear_queue()
    assert window.queue == [] and window.table.rowCount() == 0


_KEEP_ALIVE: list[QMimeData] = []  # events only reference the mime data


def _drop(widget: Any, paths: list[Path]) -> tuple[QDragEnterEvent, QDropEvent]:
    mime = QMimeData()
    _KEEP_ALIVE.append(mime)
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    enter = QDragEnterEvent(
        QPointF(widget.rect().center()),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    drop = QDropEvent(
        QPointF(widget.rect().center()),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    return enter, drop


def test_drag_and_drop_into_window(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    a = synthetic.scanned_pdf(tmp_path / "a.pdf")
    enter, drop = _drop(window, [a])
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    window.dropEvent(drop)
    window.drop_zone.dragLeaveEvent(enter)
    assert window.queue == [a]
    _, empty_drop = _drop(window, [])
    plain = QMimeData()
    _KEEP_ALIVE.append(plain)
    plain.setText("x")
    text_enter = QDragEnterEvent(
        QPointF(window.rect().center()),
        Qt.DropAction.CopyAction,
        plain,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.drop_zone.dragEnterEvent(text_enter)
    assert not text_enter.isAccepted()
    window.drop_zone.dropEvent(empty_drop)
    assert window.queue == [a]


def test_run_converts_and_reports(qtbot: QtBot, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "sub").mkdir(parents=True)
    synthetic.scanned_pdf(docs / "sub" / "a.pdf")
    synthetic.digital_pdf(docs / "b.pdf")
    synthetic.corrupt_pdf(docs / "c.pdf")
    (docs / "x_searchable.pdf").write_bytes(b"%PDF")
    opened: list[Path] = []
    window = make_window(qtbot, tmp_path)
    window.folder_opener = opened.append
    window.add_paths([docs])
    run_and_wait(qtbot, window)
    assert window.last_summary is not None
    assert window.last_summary.count(Outcome.CONVERTED) == 1
    assert window.last_summary.count(Outcome.PRESERVED) == 1
    assert window.last_summary.count(Outcome.FAILED) == 1
    statuses = [window.table.item(r, 2).text() for r in range(window.table.rowCount())]
    assert any("Converted" in s for s in statuses) and any("Failed" in s for s in statuses)
    assert "1 converted" in window.summary_label.text()
    assert "not processed" in window.summary_label.text()
    assert window.open_button.isEnabled()
    window.open_result_folder()
    assert opened and opened[0] in {docs, docs / "sub"}
    assert window.progress.value() == 1
    assert window.status_label.text() == "Ready."


def test_ask_prompt_and_cancel(qtbot: QtBot, tmp_path: Path) -> None:
    a = synthetic.scanned_pdf(tmp_path / "a.pdf")
    (tmp_path / "a_searchable.pdf").write_bytes(b"old")
    window = make_window(qtbot, tmp_path)
    asked: list[str] = []

    def prompter(kind: str, payload: dict[str, object]) -> Decision:
        asked.append(kind)
        return Decision(Choice.YES)

    window.prompter = prompter
    window.add_paths([a])
    run_and_wait(qtbot, window)
    assert asked == ["output"]
    assert (tmp_path / "a_searchable.pdf").read_bytes() != b"old"


def test_password_prompt_unlocks_and_restricted_setting(qtbot: QtBot, tmp_path: Path) -> None:
    """ADR 0011 in the window: password asked once, restricted PDFs follow the setting."""
    from searchify_pdf.application.workflow import PasswordAnswer

    statement = synthetic.encrypted_pdf(tmp_path / "statement.pdf")
    restricted = synthetic.restricted_pdf(tmp_path / "restricted.pdf")
    window = make_window(qtbot, tmp_path)
    asked: list[tuple[str, object]] = []

    def prompter(kind: str, payload: dict[str, object]) -> Decision | PasswordAnswer:
        asked.append((kind, payload.get("retry")))
        if kind == "password":
            return PasswordAnswer(Choice.YES, "secret")
        return Decision(Choice.CANCEL)

    window.prompter = prompter
    assert not window.restricted_box.isChecked()
    window.restricted_box.setChecked(True)
    assert window.form_settings().process_restricted_pdfs and window.dirty
    assert window.save_settings()
    window.add_paths([statement, restricted])
    run_and_wait(qtbot, window)
    assert asked == [("password", False)]
    assert window.last_summary is not None
    assert window.last_summary.count(Outcome.CONVERTED) == 2
    assert window.restricted_box.text().startswith("Also process PDFs")


def test_gui_decisions_ignore_mismatched_answers() -> None:
    import threading

    from searchify_pdf.application.workflow import PasswordAnswer
    from searchify_pdf.ui.batch_thread import GuiDecisions, _PromptBridge

    answers: list[Decision | PasswordAnswer] = [
        PasswordAnswer(Choice.YES, "x"),
        Decision(Choice.YES),
    ]
    bridge = _PromptBridge(lambda kind, payload: answers.pop(0))
    bridge.request.connect(bridge.handle)
    decisions = GuiDecisions(bridge, threading.Event())
    assert decisions.existing_output(Path("a"), Path("b")) == Decision(Choice.CANCEL)
    assert decisions.password(Path("a"), False) == PasswordAnswer(Choice.CANCEL)
    assert bridge.answer == Decision(Choice.CANCEL)  # no password kept after answering


def test_cancel_running_batch(qtbot: QtBot, tmp_path: Path) -> None:
    sources = [synthetic.scanned_pdf(tmp_path / f"{i}.pdf") for i in range(3)]
    window = make_window(qtbot, tmp_path, FakeEngine(delay=10))
    window.add_paths(sources)
    window.start()
    assert window.running and window.cancel_button.isEnabled()
    window.start()  # second start while running is ignored
    qtbot.waitUntil(lambda: window.finished_count > 0 or window.total > 0, timeout=5000)
    window.cancel()
    assert window.status_label.text() == "Cancelling…"
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    assert window.last_summary is not None
    assert window.last_summary.count(Outcome.CANCELLED) == 3
    assert sorted(p.name for p in tmp_path.glob("*.pdf")) == ["0.pdf", "1.pdf", "2.pdf"]


def test_settings_save_and_language_switch(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    window.ui_language_combo.setCurrentIndex(
        window.ui_language_combo.findData(UiLanguage.GERMAN.value)
    )
    window.worker_combo.setCurrentIndex(window.worker_combo.findData(WorkerMode.FIXED.value))
    window.worker_spin.setValue(3)
    window.stats_box.setChecked(True)
    assert window.dirty and window.save_button.isEnabled() and window.worker_spin.isEnabled()
    assert window.settings_status.text() == "Unsaved changes"
    assert window.save_settings()
    assert window.tabs.tabText(0) == "Umwandeln"
    assert window.start_button.text() == "Starten"
    data = json.loads((tmp_path / SETTINGS_FILE_NAME).read_text())
    assert data["ui_language"] == "de" and data["fixed_workers"] == 3 and data["statistics_enabled"]
    assert not window.dirty
    window.suffix_edit.setText("_ocr")
    window.revert_settings()
    assert window.suffix_edit.text() == "_searchable"


def test_invalid_form_disables_save(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    window.suffix_edit.setText("bad/name")
    assert not window.save_button.isEnabled()
    assert "suffix_invalid" in window.settings_status.text()
    assert window.dirty
    assert not window.save_settings()
    window.suffix_edit.setText("_ocr")
    assert window.suffix_example.text() == "Example: Scan_ocr.pdf"
    for box in window.language_boxes.values():
        box.setChecked(False)
    assert "languages_empty" in window.settings_status.text()


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="POSIX permissions; root ignores them"
)
def test_save_failure_keeps_changes_and_old_file(qtbot: QtBot, tmp_path: Path) -> None:
    SettingsRepository(tmp_path).save(Settings(), None)
    before = (tmp_path / SETTINGS_FILE_NAME).read_bytes()
    window = make_window(qtbot, tmp_path)
    window.suffix_edit.setText("_ocr")
    tmp_path.chmod(0o555)
    try:
        assert not window.save_settings()
    finally:
        tmp_path.chmod(0o755)
    assert window.suffix_edit.text() == "_ocr" and window.dirty
    assert "Move Searchify PDF" in window.message.shown[-1]  # type: ignore[attr-defined]
    assert (tmp_path / SETTINGS_FILE_NAME).read_bytes() == before


def test_save_failure_other_error(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from searchify_pdf.storage import settings_repository

    window = make_window(qtbot, tmp_path)
    window.suffix_edit.setText("_ocr")

    def full(*_: object) -> None:
        raise OSError(28, "No space left")

    monkeypatch.setattr(settings_repository, "atomic_write_bytes", full)
    assert not window.save_settings()
    assert "disk_full" in window.settings_status.text()


def test_read_only_and_malformed_notices(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / SETTINGS_FILE_NAME).write_text("{broken")
    monkeypatch.setattr(SettingsRepository, "is_writable", lambda self: False)
    window = make_window(qtbot, tmp_path)
    assert not window.settings_notice.isHidden()
    text = window.settings_notice.text()
    assert "could not be read" in text and "Move Searchify PDF" in text


def test_stale_settings_reload_and_overwrite(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    other = SettingsRepository(tmp_path)
    other.save(Settings(theme=Theme.DARK), None)
    window.suffix_edit.setText("_ocr")
    window.message = Messages(Std.Reset)
    assert window.save_settings()
    assert window.saved.theme is Theme.DARK and window.suffix_edit.text() == "_searchable"
    fp = other.load().fingerprint
    other.save(Settings(theme=Theme.LIGHT), fp)
    window.suffix_edit.setText("_ocr")
    window.message = Messages(Std.Save)
    assert window.save_settings()
    assert other.load().settings.output_suffix == "_ocr"
    fp = other.load().fingerprint
    other.save(Settings(), fp)
    window.suffix_edit.setText("_x")
    window.message = Messages(Std.Cancel)
    assert not window.save_settings()
    assert window.dirty


def test_close_prompts(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()  # nothing unsaved
    window.suffix_edit.setText("_ocr")
    for answer, accepted in ((Std.Cancel, False), (Std.Discard, True)):
        window.message = Messages(answer)
        event = QCloseEvent()
        window.closeEvent(event)
        assert event.isAccepted() is accepted
    assert not (tmp_path / SETTINGS_FILE_NAME).exists()  # discard never saves silently
    window.message = Messages(Std.Save)
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()
    assert SettingsRepository(tmp_path).load().settings.output_suffix == "_ocr"


def test_close_with_failed_save_stays_open(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from searchify_pdf.storage import settings_repository

    window = make_window(qtbot, tmp_path)
    window.suffix_edit.setText("_ocr")

    def broken(*_: object) -> None:
        raise OSError(5, "I/O")

    monkeypatch.setattr(settings_repository, "atomic_write_bytes", broken)
    window.message = Messages(Std.Save, Std.Ok)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()


def test_close_when_the_batch_ends_during_the_question(qtbot: QtBot, tmp_path: Path) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    window = make_window(qtbot, tmp_path, FakeEngine(delay=0.2))
    window.add_paths([src])
    window.start()

    def answer_late(*_: object) -> QMessageBox.StandardButton:
        qtbot.waitUntil(lambda: not window.running, timeout=20000)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return Std.Yes

    window.message = answer_late
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()


def test_close_while_running(qtbot: QtBot, tmp_path: Path) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    window = make_window(qtbot, tmp_path, FakeEngine(delay=10))
    window.add_paths([src])
    window.start()
    window.message = Messages(Std.No)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and window.running
    window.message = Messages(Std.Yes)
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()
    qtbot.waitUntil(lambda: not window.running, timeout=20000)


def test_statistics_view_and_reset(qtbot: QtBot, tmp_path: Path) -> None:
    SettingsRepository(tmp_path).save(Settings(statistics_enabled=True), None)
    window = make_window(qtbot, tmp_path)
    assert "unavailable" in window.stats_view.toPlainText()
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf")])
    run_and_wait(qtbot, window)
    text = window.stats_view.toPlainText()
    assert "Documents: 1" in text and "median" in text and "estimate" in text
    assert "not measured" in text
    window.message = Messages(Std.No)
    window.reset_statistics()
    assert window.stats_repo.load().attempted == 1
    window.message = Messages(Std.Yes)
    window.reset_statistics()
    assert window.stats_repo.load().attempted == 0


def test_statistics_errors(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from searchify_pdf.storage.statistics import (
        STATS_FILE_NAME,
        StatisticsError,
        StatisticsRepository,
    )

    SettingsRepository(tmp_path).save(Settings(statistics_enabled=True), None)
    (tmp_path / STATS_FILE_NAME).write_text("{bad")
    window = make_window(qtbot, tmp_path)
    assert "json_invalid" in window.stats_view.toPlainText()

    def fail(self: StatisticsRepository) -> None:
        raise StatisticsError("permission_denied")

    monkeypatch.setattr(StatisticsRepository, "reset", fail)
    window.message = Messages(Std.Yes)
    window.reset_statistics()
    assert "permission_denied" in window.stats_view.toPlainText()
    monkeypatch.setattr(StatisticsRepository, "record_batch", lambda *a, **k: "disk_full")
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf")])
    run_and_wait(qtbot, window)
    assert "Statistics could not be saved: disk_full" in window.summary_label.text()
    assert (tmp_path / "a_searchable.pdf").exists()  # conversion kept despite stats failure


def test_install_launcher(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    window = make_window(qtbot, tmp_path)
    window.install_launcher()
    assert (tmp_path / "share" / "applications" / "searchify-pdf.desktop").exists()
    assert "Added to the app menu" in window.message.shown[-1]  # type: ignore[attr-defined]
    (tmp_path / "blocked").write_text("file, not a dir")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "blocked"))
    window.install_launcher()
    assert "Could not add launcher" in window.message.shown[-1]  # type: ignore[attr-defined]


def test_check_for_updates(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    assert window.update_button.text() == "Check for updates"
    opened: list[str] = []
    window.url_opener = opened.append
    release = threading.Event()
    page = f"{RELEASES_PAGE}/tag/v9.0.0"

    def slow_check() -> UpdateCheck:
        release.wait(10)
        return UpdateCheck(UpdateStatus.NEWER, "9.0.0", page)

    messages = Messages(Std.Yes, Std.No)
    window.message = messages
    window.update_checker = slow_check
    window.check_for_updates()
    assert not window.update_button.isEnabled()
    assert window.update_button.text() == "Checking…"
    window.retranslate()
    assert window.update_button.text() == "Checking…"
    window.check_for_updates()  # a second click while checking is ignored
    release.set()
    qtbot.waitUntil(window.update_button.isEnabled)
    assert window.update_button.text() == "Check for updates"
    assert opened == [page]
    assert f"9.0.0 is available (you have {__version__})" in messages.shown[-1]
    assert len(messages.shown) == 1

    def answer(result: UpdateCheck) -> str:
        window.update_checker = lambda: result
        window.check_for_updates()
        qtbot.waitUntil(window.update_button.isEnabled)
        return messages.shown[-1]

    assert "9.0.0 is available" in answer(UpdateCheck(UpdateStatus.NEWER, "9.0.0", page))
    assert opened == [page]  # answered No
    assert "is the latest version" in answer(UpdateCheck(UpdateStatus.CURRENT, "0.1.0"))
    assert "Could not check for updates: offline" in answer(
        UpdateCheck(UpdateStatus.FAILED, error="offline")
    )


def test_themes(qtbot: QtBot, tmp_path: Path) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    assert theme.apply_theme(app, Theme.DARK) is theme.DARK
    assert theme.apply_theme(app, Theme.LIGHT) is theme.LIGHT
    assert theme.apply_theme(app, Theme.SYSTEM) in {theme.LIGHT, theme.DARK}
    assert theme.DARK.accent in theme.stylesheet(theme.DARK)
    window = make_window(qtbot, tmp_path)
    window.theme_combo.setCurrentIndex(window.theme_combo.findData(Theme.DARK.value))
    assert window.save_settings()
    assert theme.DARK.window in app.styleSheet()


def test_engine_label_survives_probe_failure(qtbot: QtBot, tmp_path: Path) -> None:
    class Broken(FakeEngine):
        def capabilities(self) -> Any:
            raise RuntimeError("no engine")

    window = make_window(qtbot, tmp_path, Broken())
    assert "unavailable (no engine)" in window.engine_label.text()


def test_file_open_events_queue_and_start(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    flt = FileOpenFilter(window)
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    assert flt.eventFilter(window, QFileOpenEvent(str(src)))
    assert flt.eventFilter(window, QFileOpenEvent(""))
    other = synthetic.scanned_pdf(tmp_path / "b.pdf")
    assert flt.eventFilter(window, QFileOpenEvent(str(other)))
    assert not window.running  # one batch for all files of a drop, a moment later
    qtbot.waitUntil(lambda: window.last_summary is not None, timeout=20000)
    assert window.last_summary is not None
    assert window.last_summary.count(Outcome.CONVERTED) == 2
    assert not flt.eventFilter(window, QCloseEvent())


def test_create_window_drop_launch_uses_saved_settings(qtbot: QtBot, tmp_path: Path) -> None:
    SettingsRepository(tmp_path).save(Settings(output_suffix="_ocr"), None)
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    _app, window = app_module.create_window(
        Settings(output_suffix="_ocr"), [src], tmp_path, lambda: FakeEngine()
    )
    qtbot.addWidget(window)
    assert window.run_overrides is None
    qtbot.waitUntil(lambda: (tmp_path / "a_ocr.pdf").exists(), timeout=20000)
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    _app, window2 = app_module.create_window(
        Settings(output_suffix="_cli"), [], tmp_path, lambda: FakeEngine()
    )
    qtbot.addWidget(window2)
    assert window2.run_overrides is not None and window2.run_settings().output_suffix == "_cli"
    assert window2._default_engine().name == "ocrmypdf"


class _FakeApp:
    def __init__(self) -> None:
        self.quit_on_last_window: list[bool] = []
        self.exits: list[int] = []

    def setQuitOnLastWindowClosed(self, value: bool) -> None:
        self.quit_on_last_window.append(value)

    def exit(self, code: int) -> None:
        self.exits.append(code)


def _background(
    qtbot: QtBot, tmp_path: Path, paths: list[Path], *answers: QMessageBox.StandardButton
) -> tuple[_FakeApp, MainWindow, Messages]:
    _app, window = app_module.create_window(Settings(), paths, tmp_path, lambda: FakeEngine())
    qtbot.addWidget(window)
    messages = Messages(*answers)
    window.message = messages
    fake = _FakeApp()
    app_module.run_in_background(fake, window)  # type: ignore[arg-type]
    assert fake.quit_on_last_window == [False]  # closing a question must not quit
    qtbot.waitUntil(lambda: bool(fake.exits) or window.isVisible(), timeout=20000)
    return fake, window, messages


def test_drop_launch_in_background_quits_silently_on_success(qtbot: QtBot, tmp_path: Path) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    fake, window, messages = _background(qtbot, tmp_path, [src])
    assert fake.exits == [0] and not window.isVisible() and not messages.shown
    assert (tmp_path / "a_searchable.pdf").exists()
    assert window.batch_done is None


def test_drop_launch_in_background_reports_problems(qtbot: QtBot, tmp_path: Path) -> None:
    bad = synthetic.corrupt_pdf(tmp_path / "bad.pdf")
    fake, window, messages = _background(qtbot, tmp_path, [bad], Std.No)
    assert fake.exits == [1] and not window.isVisible()
    assert "need your attention" in messages.shown[-1] and "1 failed" in messages.shown[-1]
    bad2 = synthetic.corrupt_pdf(tmp_path / "bad2.pdf")
    fake, window, messages = _background(qtbot, tmp_path, [bad2], Std.Yes)
    assert not fake.exits and window.isVisible()
    assert fake.quit_on_last_window == [False, True]


def test_drop_launch_waits_for_a_batch_started_meanwhile(qtbot: QtBot, tmp_path: Path) -> None:
    _app, window = app_module.create_window(Settings(), [], tmp_path, lambda: FakeEngine())
    qtbot.addWidget(window)
    fake = _FakeApp()
    app_module.run_in_background(fake, window)  # type: ignore[arg-type]
    hook = window.batch_done
    assert hook is not None
    window.batch = object()  # type: ignore[assignment]  # pretend a new batch runs
    hook(BatchSummary((), (), 0.0, 1))
    window.batch = None
    assert not fake.exits and window.batch_done is hook
    hook(BatchSummary((), (), 0.0, 1))
    assert fake.exits == [0]


def test_drop_launch_reports_a_problem_of_an_earlier_batch(qtbot: QtBot, tmp_path: Path) -> None:
    _app, window = app_module.create_window(Settings(), [], tmp_path, lambda: FakeEngine())
    qtbot.addWidget(window)
    window.message = messages = Messages(Std.No)
    fake = _FakeApp()
    app_module.run_in_background(fake, window)  # type: ignore[arg-type]
    hook = window.batch_done
    assert hook is not None
    window.batch = object()  # type: ignore[assignment]  # files dropped meanwhile
    hook(_failed_summary(tmp_path))
    window.batch = None
    hook(BatchSummary((), (), 0.0, 1))
    assert fake.exits == [1] and messages.shown


def _failed_summary(tmp_path: Path) -> BatchSummary:
    job = JobResult(0, tmp_path / "a.pdf", None, Outcome.FAILED, Reason.INVALID_PDF)
    return BatchSummary((job,), (), 0.0, 1)


@pytest.mark.parametrize("still_running", [True, False])
def test_drop_launch_keeps_files_dropped_during_the_question(
    qtbot: QtBot, tmp_path: Path, still_running: bool
) -> None:
    _app, window = app_module.create_window(Settings(), [], tmp_path, lambda: FakeEngine())
    qtbot.addWidget(window)
    fake = _FakeApp()
    app_module.run_in_background(fake, window)  # type: ignore[arg-type]
    hook = window.batch_done
    assert hook is not None

    def answer_no(*_: object) -> QMessageBox.StandardButton:
        # a macOS open event is delivered while the question is open: its batch starts
        if still_running:
            window.batch = object()  # type: ignore[assignment]
        else:
            window.queue.append(tmp_path / "b.pdf")  # waiting for further events
        return Std.No

    window.message = answer_no
    hook(_failed_summary(tmp_path))
    assert not fake.exits and window.batch_done is hook
    window.batch = None
    window.queue.clear()
    window.message = messages = Messages()
    hook(BatchSummary((), (), 0.0, 1))
    assert fake.exits == [1] and not messages.shown  # the failure was reported once


def test_drop_launch_reports_a_batch_that_failed_during_the_question(
    qtbot: QtBot, tmp_path: Path
) -> None:
    _app, window = app_module.create_window(Settings(), [], tmp_path, lambda: FakeEngine())
    qtbot.addWidget(window)
    fake = _FakeApp()
    app_module.run_in_background(fake, window)  # type: ignore[arg-type]
    hook = window.batch_done
    assert hook is not None
    shown: list[str] = []

    def answer_no(icon: object, title: str, text: str, buttons: object) -> object:
        shown.append(text)
        if len(shown) == 1:
            hook(_failed_summary(tmp_path))  # the next batch ends inside the question
            assert not fake.exits
        return Std.No

    window.message = answer_no  # type: ignore[assignment]
    hook(_failed_summary(tmp_path))
    assert len(shown) == 2 and fake.exits == [1]


def _started_by_finder(
    qtbot: QtBot, tmp_path: Path, settings: Settings, grace_ms: int
) -> tuple[_FakeApp, MainWindow, FileOpenFilter]:
    SettingsRepository(tmp_path).save(settings, None)
    _app, window = app_module.create_window(settings, [], tmp_path, lambda: FakeEngine())
    qtbot.addWidget(window)
    window.message = Messages()
    fake = _FakeApp()
    app_module.show_or_wait_for_files(fake, window, grace_ms)  # type: ignore[arg-type]
    assert not window.isVisible()
    return fake, window, FileOpenFilter(window)


def test_finder_drop_launch_works_in_the_background(qtbot: QtBot, tmp_path: Path) -> None:
    fake, window, events = _started_by_finder(qtbot, tmp_path, Settings(), 60000)
    for name in ("a.pdf", "b.pdf"):
        source = synthetic.scanned_pdf(tmp_path / name)
        assert events.eventFilter(window, QFileOpenEvent(str(source)))
    qtbot.waitUntil(lambda: bool(fake.exits), timeout=20000)
    assert fake.exits == [0] and not window.isVisible()
    assert (tmp_path / "a_searchable.pdf").exists() and (tmp_path / "b_searchable.pdf").exists()


def test_finder_drop_launch_can_show_the_window(qtbot: QtBot, tmp_path: Path) -> None:
    shown = Settings(show_window_on_drop=True)
    fake, window, events = _started_by_finder(qtbot, tmp_path, shown, 60000)
    source = synthetic.scanned_pdf(tmp_path / "a.pdf")
    assert events.eventFilter(window, QFileOpenEvent(str(source)))
    assert window.isVisible() and window.files_opened is None
    qtbot.waitUntil(lambda: (tmp_path / "a_searchable.pdf").exists(), timeout=20000)
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    assert not fake.exits


def test_bundle_started_without_files_shows_the_window(qtbot: QtBot, tmp_path: Path) -> None:
    fake, window, events = _started_by_finder(qtbot, tmp_path, Settings(), 10)
    qtbot.waitUntil(window.isVisible, timeout=5000)
    source = synthetic.scanned_pdf(tmp_path / "a.pdf")  # a later drop keeps the window
    assert events.eventFilter(window, QFileOpenEvent(str(source)))
    qtbot.waitUntil(lambda: window.last_summary is not None, timeout=20000)
    assert window.isVisible() and not fake.exits


def test_render_icon_for_the_macos_bundle(tmp_path: Path) -> None:
    from scripts.render_icon import render

    render(tmp_path / "icon.png", 256)
    image = QImage(str(tmp_path / "icon.png"))
    assert (image.width(), image.height()) == (256, 256)
    assert image.pixelColor(0, 0).alpha() == 0  # transparent corner
    assert image.pixelColor(128, 128).alpha() == 255


def test_show_window_on_drop_setting(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    assert not window.show_window_box.isChecked()
    assert "dropped onto the app" in window.show_window_box.text()
    window.show_window_box.setChecked(True)
    assert window.save_settings()
    assert SettingsRepository(tmp_path).load().settings.show_window_on_drop


def test_batch_thread_internal_error_and_cancelled_prompts(qtbot: QtBot, tmp_path: Path) -> None:
    class Exploding(FakeEngine):
        def readiness_problem(self, languages: tuple[str, ...]) -> Any:
            raise RuntimeError("kaboom")

    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    thread = BatchThread(Settings(), [src], Exploding(), lambda k, p: Decision(Choice.NO))
    with qtbot.waitSignal(thread.done, timeout=10000):
        thread.start()
    thread.wait()
    assert thread.summary is not None and "kaboom" in thread.summary.statistics_error
    bridge = _PromptBridge(lambda k, p: Decision(Choice.YES))
    decisions = GuiDecisions(bridge, thread.cancel_event)
    thread.cancel()
    assert decisions.existing_output(src, src).choice is Choice.CANCEL  # type: ignore[union-attr]
    bridge.handle("text", {})
    assert bridge.answer.choice is Choice.YES


def test_existing_text_prompt_goes_through_bridge(qtbot: QtBot, tmp_path: Path) -> None:
    from searchify_pdf.domain.settings import ExistingTextPolicy

    SettingsRepository(tmp_path).save(Settings(existing_text_policy=ExistingTextPolicy.ASK), None)
    window = make_window(qtbot, tmp_path)
    payloads: list[dict[str, object]] = []

    def prompter(kind: str, payload: dict[str, object]) -> Decision:
        payloads.append(payload)
        return Decision(Choice.NO)

    window.prompter = prompter
    window.add_paths([synthetic.digital_pdf(tmp_path / "d.pdf")])
    run_and_wait(qtbot, window)
    assert payloads[0]["text_pages"] == 1
    assert window.last_summary is not None and window.last_summary.count(Outcome.PRESERVED) == 1


def test_edge_paths(qtbot: QtBot, tmp_path: Path) -> None:
    from searchify_pdf.domain.jobs import JobEvent, JobState

    window = make_window(qtbot, tmp_path, FakeEngine(delay=0.5))
    window.open_result_folder()  # no summary yet: nothing happens
    window.cancel()  # nothing running: no-op
    empty = tmp_path / "empty"
    empty.mkdir()
    window.add_paths([empty])
    run_and_wait(qtbot, window)
    assert "No PDFs found." in window.summary_label.text()
    window._on_event(JobEvent(99, tmp_path / "x.pdf", JobState.RUNNING))  # unknown job id
    natural = synthetic.scanned_pdf(tmp_path / "Report_searchable.pdf")
    window.add_paths([natural])
    window.start()
    window.add_paths([tmp_path / "later.pdf"])  # queued while running, table untouched
    window.clear_queue()  # ignored while running
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    details = window.table.item(0, 3).text()
    assert "Name ends like a searchable copy" in details
    window.ui_language_combo.setCurrentIndex(window.ui_language_combo.findData("de"))
    assert window.save_settings()
    assert "Abgeschlossen" in window.summary_label.text()  # summary re-rendered in German
    window._on_done(window.last_summary)  # type: ignore[arg-type]  # no thread attached


def test_failed_job_tooltip_has_engine_detail(qtbot: QtBot, tmp_path: Path) -> None:
    from searchify_pdf.domain.jobs import Reason

    window = make_window(qtbot, tmp_path, FakeEngine(fail=Reason.ENGINE_FAILED))
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf")])
    run_and_wait(qtbot, window)
    assert "fake failure" in window.table.item(0, 3).toolTip()


def test_file_open_while_running_starts_after_the_batch(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path, FakeEngine(delay=1))
    flt = FileOpenFilter(window)
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf")])
    window.start()
    b = synthetic.scanned_pdf(tmp_path / "b.pdf")
    assert flt.eventFilter(window, QFileOpenEvent(str(b)))
    assert b in window.queue and window.autostart_pending
    qtbot.waitUntil(lambda: (tmp_path / "a_searchable.pdf").exists(), timeout=20000)
    qtbot.waitUntil(lambda: (tmp_path / "b_searchable.pdf").exists(), timeout=20000)
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    assert window.queue == [] and not window.autostart_pending


def test_paths_added_during_a_run_stay_queued(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path, FakeEngine(delay=0.5))
    a = synthetic.scanned_pdf(tmp_path / "a.pdf")
    window.add_paths([a])
    window.start()
    b = synthetic.scanned_pdf(tmp_path / "b.pdf")
    window.add_paths([b, a])  # a is already part of the running batch
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    assert window.queue == [b]
    assert not (tmp_path / "b_searchable.pdf").exists()  # no surprise autostart
    assert "1 more item(s)" in window.summary_label.text()
    assert window.start_button.isEnabled()
    run_and_wait(qtbot, window)
    assert (tmp_path / "b_searchable.pdf").exists() and window.queue == []
    assert "more item(s)" not in window.summary_label.text()


def test_statistics_follow_the_batch_snapshot(qtbot: QtBot, tmp_path: Path) -> None:
    from dataclasses import replace

    SettingsRepository(tmp_path).save(Settings(statistics_enabled=True), None)
    window = make_window(qtbot, tmp_path, FakeEngine(delay=0.5))
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf")])
    window.start()
    window.saved = replace(window.saved, statistics_enabled=False)  # changed mid-run
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    assert window.stats_repo.load().attempted == 1


def test_batch_thread_run_synchronously(tmp_path: Path) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    thread = BatchThread(Settings(), [src], FakeEngine(), lambda k, p: Decision(Choice.NO))
    plans: list[int] = []
    thread.planned.connect(plans.append)
    thread.run()  # executes the batch in this (traced) thread
    assert thread.summary is not None and thread.summary.count(Outcome.CONVERTED) == 1
    assert plans == [1]

    class Exploding(FakeEngine):
        def readiness_problem(self, languages: tuple[str, ...]) -> Any:
            raise RuntimeError("kaboom")

    broken = BatchThread(Settings(), [src], Exploding(), lambda k, p: Decision(Choice.NO))
    broken.run()
    assert (
        broken.summary is not None and "internal error: kaboom" in broken.summary.statistics_error
    )


def test_gui_decisions_from_worker_thread(qtbot: QtBot, tmp_path: Path) -> None:
    import threading

    bridge = _PromptBridge(lambda kind, payload: Decision(Choice.YES, kind == "text"))
    bridge.request.connect(bridge.handle, Qt.ConnectionType.BlockingQueuedConnection)
    decisions = GuiDecisions(bridge, threading.Event())
    answers: list[Decision | None] = []

    def worker() -> None:
        answers.append(decisions.existing_output(tmp_path / "a.pdf", tmp_path / "b.pdf"))
        answers.append(decisions.existing_text(tmp_path / "a.pdf", 1, 2))

    t = threading.Thread(target=worker)
    t.start()
    qtbot.waitUntil(lambda: len(answers) == 2, timeout=5000)
    t.join()
    assert answers == [Decision(Choice.YES), Decision(Choice.YES, True)]


def test_smoke_test_entry(qtbot: QtBot, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    assert (
        app_module.smoke_test(Settings(), [src], tmp_path, engine_factory=lambda: FakeEngine()) == 0
    )
    assert "gui-smoke ok" in capsys.readouterr().out
    assert app_module.smoke_test(Settings(), [], tmp_path, engine_factory=lambda: FakeEngine()) == 0
    bad = synthetic.corrupt_pdf(tmp_path / "bad.pdf")
    assert (
        app_module.smoke_test(Settings(), [bad], tmp_path, engine_factory=lambda: FakeEngine()) == 1
    )


# -- opt-in user-profile settings (ADR 0012, issue #9) -------------------------------


def profile_home(tmp_path: Path) -> SettingsHome:
    app, profile = tmp_path / "app", tmp_path / "profile" / "searchify-pdf"
    app.mkdir()
    return SettingsHome(app, Location.PORTABLE, app, profile)


def located_window(qtbot: QtBot, folder: Path, home: SettingsHome) -> MainWindow:
    window = MainWindow(SettingsRepository(folder), FakeEngine, home=home)
    window.message = Messages()
    qtbot.addWidget(window)
    return window


def test_no_location_button_without_a_home_or_with_the_override(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SettingsRepository, "is_writable", lambda self: False)
    window = make_window(qtbot, tmp_path)
    assert window.location_button.isHidden() and not window.relocate_settings()
    override = SettingsHome(tmp_path, Location.OVERRIDE, tmp_path, tmp_path / "p")
    window = located_window(qtbot, tmp_path, override)
    assert window.location_button.isHidden()


def test_writable_portable_folder_offers_no_profile(qtbot: QtBot, tmp_path: Path) -> None:
    home = profile_home(tmp_path)
    window = located_window(qtbot, home.app_dir, home)
    assert window.location_button.isHidden()


def test_read_only_app_folder_opts_in_to_the_profile_and_back(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = profile_home(tmp_path)
    writable = {home.app_dir: False}
    monkeypatch.setattr(
        SettingsRepository, "is_writable", lambda self: writable.get(self.directory, True)
    )
    window = located_window(qtbot, home.app_dir, home)
    assert not window.location_button.isHidden()
    assert window.location_button.text() == "Store settings in my user profile"
    assert "Move Searchify PDF" in window.settings_notice.text()

    window.message = Messages(Std.No)  # declined: nothing written anywhere
    assert not window.relocate_settings()
    assert not home.profile_dir.exists()

    window.suffix_edit.setText("_ocr")
    window.message = Messages(Std.Yes)
    assert window.relocate_settings()
    assert "user profile" in window.message.shown[0]  # type: ignore[attr-defined]
    assert window.repository.directory == home.profile_dir
    assert SettingsRepository(home.profile_dir).load().settings.output_suffix == "_ocr"
    assert not (home.app_dir / SETTINGS_FILE_NAME).exists()
    assert "as you chose" in window.settings_notice.text()
    assert str(home.profile_dir) in window.settings_path_label.text()
    assert window.stats_repo.path.parent == home.profile_dir
    assert not window.dirty
    # saving now goes to the profile
    window.suffix_edit.setText("_txt")
    assert window.save_settings()
    assert SettingsRepository(home.profile_dir).load().settings.output_suffix == "_txt"

    # the app folder became writable: offer to go back
    writable[home.app_dir] = True
    window.retranslate()
    assert window.location_button.text() == "Store settings next to the app again"
    window.message = Messages(Std.Yes)
    assert window.relocate_settings()
    assert window.repository.directory == home.app_dir
    assert SettingsRepository(home.app_dir).load().settings.output_suffix == "_txt"
    assert window.location_button.isHidden()


def test_relocation_reports_invalid_form_and_write_failures(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from searchify_pdf.ui import main_window

    home = profile_home(tmp_path)
    monkeypatch.setattr(SettingsRepository, "is_writable", lambda self: False)
    window = located_window(qtbot, home.app_dir, home)
    for box in window.language_boxes.values():
        box.setChecked(False)
    window.message = Messages(Std.Yes)
    assert not window.relocate_settings()
    assert "languages_empty" in window.settings_status.text()
    window.language_boxes["eng"].setChecked(True)

    def broken(*_: object) -> str:
        raise PermissionError(13, "denied")

    monkeypatch.setattr(main_window, "store_settings", broken)
    window.message = Messages(Std.Yes)
    assert not window.relocate_settings()
    assert "PermissionError" in window.settings_status.text()
    assert window.repository.directory == home.app_dir


def test_create_window_passes_the_settings_home(qtbot: QtBot, tmp_path: Path) -> None:
    home = profile_home(tmp_path)
    _app, window = app_module.create_window(Settings(), [], home.app_dir, home=home)
    qtbot.addWidget(window)
    assert window.home is home


# -- existing-text cross-check (#6) --------------------------------------------------


def test_text_question_includes_the_cross_check(qtbot: QtBot, tmp_path: Path) -> None:
    from searchify_pdf.domain.text_quality import TextQuality, Verdict

    window = make_window(qtbot, tmp_path)
    payload: dict[str, object] = {"source": "/x/scan.pdf", "text_pages": 2, "pages": 3}
    plain = window.text_question(payload)
    assert "“scan.pdf” already has text on 2 of 3" in plain and "fresh" not in plain
    payload["quality"] = TextQuality(0.4, 2, Verdict.POOR)
    assert window.text_question(payload).endswith(
        "agrees with the existing text on only 40 % of the words: it looks poor, "
        "replacing it is recommended."
    )


def test_cross_check_setting_round_trip(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path)
    assert window.cross_check_box.isChecked()
    assert window.cross_check_box.text().startswith("Before asking about existing text")
    window.cross_check_box.setChecked(False)
    assert window.dirty and window.save_settings()
    assert not SettingsRepository(tmp_path).load().settings.cross_check_existing_text


def test_gui_decisions_pass_the_quality_to_the_prompt(tmp_path: Path) -> None:
    from searchify_pdf.domain.text_quality import UNKNOWN

    seen: list[dict[str, object]] = []

    class Bridge:  # stands in for _PromptBridge: emit() "answers" synchronously
        def __init__(self) -> None:
            self.request = self
            self.answer: object = Decision(Choice.NO)

        def emit(self, kind: str, payload: dict[str, object]) -> None:
            seen.append(payload)

    decisions = GuiDecisions(Bridge(), threading.Event())  # type: ignore[arg-type]
    assert decisions.existing_text(tmp_path / "a.pdf", 1, 2, UNKNOWN) == Decision(Choice.NO)
    assert seen[0]["quality"] is UNKNOWN


def test_page_languages_setting_details_and_statistics(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot, tmp_path, FakeEngine(page_languages=("deu", "spa")))
    assert not window.detect_box.isChecked()
    window.detect_box.setChecked(True)
    window.stats_box.setChecked(True)
    assert window.save_settings()
    assert SettingsRepository(tmp_path).load().settings.detect_page_languages
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf", [["one"], ["two"]])])
    run_and_wait(qtbot, window)
    details = window.table.item(0, 3).text()
    assert "Page languages: German 1, uncertain 1" in details and "look like Spanish" in details
    assert "Page languages: German 1, uncertain 1" in window.summary_label.text()
    statistics = window.stats_view.toPlainText()
    configured, detected = statistics.split("Detected languages (pages):")
    assert "English: 1" in configured
    assert "German: 1" in detected and "uncertain: 1" in detected and "not measured: 0" in detected
