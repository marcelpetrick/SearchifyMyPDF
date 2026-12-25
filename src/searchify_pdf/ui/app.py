# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Qt application bootstrap.

``run_gui`` opens the main window. When paths were delivered by the OS (drop on the
launcher, "Open with", command line), they are queued, deduplicated and processed
immediately with the saved settings (VISION §3.1). Such a drop launch works in the
background unless *show window on drop* is enabled: no window, only the questions the
settings ask for, and a message at the end if anything needs attention.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox

from searchify_pdf import APP_ID, APP_NAME
from searchify_pdf.domain.jobs import BatchSummary
from searchify_pdf.domain.settings import Settings
from searchify_pdf.engines.base import OcrEngine
from searchify_pdf.platform.app_location import app_bundle
from searchify_pdf.platform.desktop import icon_bytes
from searchify_pdf.storage.settings_location import SettingsHome, current_settings_home
from searchify_pdf.storage.settings_repository import SettingsRepository
from searchify_pdf.ui.main_window import FileOpenFilter, MainWindow
from searchify_pdf.ui.theme import apply_theme
from searchify_pdf.updater.service import confirm_current_start

OPEN_EVENT_GRACE_MS = 500


def create_window(
    settings: Settings,
    paths: list[Path],
    app_dir: Path,
    engine_factory: Callable[[], OcrEngine] | None = None,
    home: SettingsHome | None = None,
) -> tuple[QApplication, MainWindow]:
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    pixmap = QPixmap()
    pixmap.loadFromData(icon_bytes())
    app.setWindowIcon(QIcon(pixmap))
    repository = SettingsRepository(app_dir)
    saved = repository.load().settings
    overrides = settings if settings != saved else None
    window = MainWindow(
        repository, engine_factory, run_overrides=overrides, app_dir=app_dir, home=home
    )
    apply_theme(app, window.saved.theme)
    app.installEventFilter(FileOpenFilter(window))
    if paths:
        window.add_paths(paths)
        QTimer.singleShot(0, window.start)
    return app, window


def run_in_background(app: QApplication, window: MainWindow) -> None:
    """Process the dropped paths without showing ``window`` (the default drop launch).

    Questions (passwords, "overwrite?") still appear as dialogs. When the batch ends the
    app quits with 0 if everything succeeded; otherwise a message offers the window with
    the details (Yes) or quits with 1 (No).
    """
    app.setQuitOnLastWindowClosed(False)  # closing a question dialog must not quit
    all_succeeded = True
    unreported = False  # a failure the user has not been asked about yet
    asking = False

    def busy() -> bool:
        # A further drop arrived meanwhile: its batch runs, or is about to start.
        return window.running or bool(window.queue)

    def finished(summary: BatchSummary) -> None:
        nonlocal all_succeeded, unreported, asking
        if not summary.succeeded:
            all_succeeded = False
            unreported = True
        if asking or busy():  # macOS delivers open events while the question is open
            return
        while unreported:
            unreported, asking = False, True
            answer = window.message(
                QMessageBox.Icon.Warning,
                APP_NAME,
                window.t("background.attention", summary=window.summary_label.text()),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            asking = False
            if answer == QMessageBox.StandardButton.Yes:
                window.batch_done = None
                app.setQuitOnLastWindowClosed(True)
                window.show()
                return
            if busy():
                return
        window.batch_done = None
        app.exit(0 if all_succeeded else 1)

    window.batch_done = finished


def show_or_wait_for_files(
    app: QApplication, window: MainWindow, grace_ms: int = OPEN_EVENT_GRACE_MS
) -> None:
    """Start without paths inside a macOS bundle: show the window unless files follow.

    Finder starts the application first and then delivers the dropped files as open
    events. If one arrives within ``grace_ms`` this is a drop launch and works in the
    background like everywhere else (ADR 0015); otherwise the window appears.
    """
    timer = QTimer(window, singleShot=True, interval=grace_ms)

    def files_opened() -> None:
        window.files_opened = None
        timer.stop()
        if window.run_settings().show_window_on_drop:
            window.show()
        else:
            run_in_background(app, window)

    def no_files() -> None:
        window.files_opened = None
        window.show()

    window.files_opened = files_opened
    timer.timeout.connect(no_files)
    timer.start()


def smoke_test(
    settings: Settings,
    paths: list[Path],
    app_dir: Path,
    *,
    timeout_seconds: float = 600.0,
    engine_factory: Callable[[], OcrEngine] | None = None,
) -> int:
    """Open the real window (e.g. offscreen), run a drop launch for ``paths`` and exit.

    Used by the packaged end-to-end test to prove the frozen GUI starts and processes a
    dropped folder with the saved settings. Prints one line and returns 0 on success.
    """
    app, window = create_window(settings, paths, app_dir, engine_factory)
    window.show()
    deadline = time.monotonic() + timeout_seconds
    app.processEvents()
    while (window.running or (paths and window.last_summary is None)) and (
        time.monotonic() < deadline
    ):
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
    summary = window.last_summary
    ok = summary.succeeded if summary is not None else not paths
    print(f"gui-smoke {'ok' if ok else 'failed'}: {window.summary_label.text()!r}", flush=True)
    window.close()
    return 0 if ok else 1


def run_gui(settings: Settings, paths: list[Path], app_dir: Path) -> int:  # pragma: no cover
    home = current_settings_home()
    app, window = create_window(settings, paths, app_dir, home=home)
    if paths and not window.run_settings().show_window_on_drop:
        run_in_background(app, window)
    elif not paths and getattr(sys, "frozen", False) and app_bundle(sys.executable):
        show_or_wait_for_files(app, window)
    else:
        window.show()
    QTimer.singleShot(0, confirm_current_start)  # the event loop runs: this version works
    return int(app.exec())
