# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Installing an update from the window (#2, ADR 0019).

Offers the installation only where the app can update itself; everywhere else
:meth:`UpdateInstaller.offer` returns False and the window offers the release page as
before. Download and swap run on daemon threads, results come back through signals.
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from searchify_pdf import APP_NAME, __version__
from searchify_pdf.platform.updates import UpdateCheck
from searchify_pdf.updater.problems import UpdateError, UpdateProblem
from searchify_pdf.updater.service import SelfUpdater

if TYPE_CHECKING:
    from searchify_pdf.ui.main_window import MainWindow

Button = QMessageBox.StandardButton


def _quit() -> None:  # pragma: no cover - ends the test process's application
    QApplication.exit(0)


class UpdateInstaller(QObject):
    progressed = Signal(int)  # percent
    staged = Signal(object)  # UpdateError or None
    installed = Signal(object)  # UpdateError or None

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.updater_factory: Callable[[], SelfUpdater] = SelfUpdater
        self.quit: Callable[[], None] = _quit
        self.installing = False  # files are being swapped: no batch, no closing
        self.updater: SelfUpdater | None = None
        self.result: UpdateCheck | None = None
        self.cancel = threading.Event()
        self.dialog: QProgressDialog | None = None
        self.progressed.connect(self._on_progress)
        self.staged.connect(self._on_staged)
        self.installed.connect(self._on_installed)

    def offer(self, result: UpdateCheck) -> bool:
        """Ask and start the update; False when the release page should be offered."""
        window = self.window
        updater = self.updater_factory()
        if window.running or self.updater is not None or updater.problem() is not None:
            return False
        answer = window.message(
            QMessageBox.Icon.Question,
            APP_NAME,
            window.t("update.offer", latest=result.latest, current=__version__),
            Button.Yes | Button.No,
        )
        if answer == Button.Yes:
            self.updater, self.result = updater, result
            self._download(updater, result.latest)
        return True

    # ------------------------------------------------------------------ steps
    def _download(self, updater: SelfUpdater, version: str) -> None:
        self.cancel = cancel = threading.Event()
        text = self.window.t("update.downloading", latest=version)
        dialog = QProgressDialog(text, self.window.t("button.cancel"), 0, 100, self.window)
        dialog.setWindowTitle(APP_NAME)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setMinimumDuration(0)
        dialog.canceled.connect(cancel.set)
        dialog.show()
        self.dialog = dialog

        def progress(done: int, total: int) -> None:
            if total:
                self.progressed.emit(done * 100 // total)

        self._run(
            lambda: updater.stage(version, progress=progress, cancel=cancel), self.staged.emit
        )

    def _run(self, step: Callable[[], None], report: Callable[[object], None]) -> None:
        def work() -> None:
            # RuntimeError: the window was closed meanwhile, its signals are gone.
            with contextlib.suppress(RuntimeError):
                try:
                    step()
                except UpdateError as error:
                    report(error)
                else:
                    report(None)

        threading.Thread(target=work, name="self-update", daemon=True).start()

    def _on_progress(self, percent: int) -> None:
        if self.dialog is not None:
            self.dialog.setValue(percent)

    def _on_staged(self, error: UpdateError | None) -> None:
        updater, dialog = self.updater, self.dialog
        assert updater is not None  # noqa: S101 - set before the thread starts
        assert dialog is not None  # noqa: S101
        cancelled = self.cancel.is_set()  # read first: closing the dialog also sets it
        self.dialog = None
        dialog.close()
        dialog.deleteLater()
        if error is None and self.window.running:  # e.g. an "open file" event of the OS
            error = UpdateError(UpdateProblem.BUSY)
        if error is None and (cancelled or not self._settle_settings()):
            error = UpdateError(UpdateProblem.CANCELLED)
        if error is not None:
            updater.discard()
            self._stopped(error)
            return
        self.installing = True
        self.window.installEventFilter(self)  # only now: Qt must not call a collected object
        self.window.setEnabled(False)
        self.window.status_label.setText(self.window.t("update.installing"))
        self._run(updater.install, self.installed.emit)

    def _on_installed(self, error: UpdateError | None) -> None:
        self.installing = False
        self.window.removeEventFilter(self)
        if error is None:
            self.quit()  # the new version is running and has confirmed its start
            return
        self.window.setEnabled(True)
        self.window.status_label.setText(self.window.t("progress.idle"))
        self._stopped(error)

    # ------------------------------------------------------------------ helpers
    def _settle_settings(self) -> bool:
        """Unsaved settings would be lost by the restart: save, discard or stop."""
        window = self.window
        if not window.dirty:
            return True
        answer = window.message(
            QMessageBox.Icon.Question,
            window.t("close.title"),
            window.t("close.text"),
            Button.Save | Button.Discard | Button.Cancel,
        )
        return answer == Button.Discard or (answer == Button.Save and window.save_settings())

    def _stopped(self, error: UpdateError) -> None:
        """Say why, and offer the release page unless the user cancelled."""
        window, result = self.window, self.result
        self.updater = self.result = None
        if error.problem is UpdateProblem.CANCELLED or result is None:
            return
        text = window.t(f"update.problem.{error.problem.value}")
        if error.detail:
            text += f"\n({error.detail})"
        answer = window.message(
            QMessageBox.Icon.Warning,
            APP_NAME,
            window.t("update.stopped", problem=text),
            Button.Yes | Button.No,
        )
        if answer == Button.Yes:
            window.url_opener(result.url)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Keep the window open while files are swapped and the new version starts."""
        if event.type() == QEvent.Type.Close:
            event.ignore()
            return True
        return super().eventFilter(watched, event)
