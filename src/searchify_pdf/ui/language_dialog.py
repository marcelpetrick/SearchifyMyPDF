# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Settings → *More languages…*: list, install and remove OCR language packs (ADR 0018).

Nothing is downloaded until the user presses *Install*. The download runs on a daemon
thread and reports through Qt signals, so the window stays responsive; cancelling or
closing the dialog discards it, and only verified data is ever written.
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from searchify_pdf.domain.languages import Catalog, PackError
from searchify_pdf.domain.settings import UiLanguage
from searchify_pdf.i18n import language_name, pack_error_text, tr
from searchify_pdf.platform.pack_download import Progress, download
from searchify_pdf.storage.language_packs import LanguagePackStore

Downloader = Callable[[Catalog, str, threading.Event, Progress], bytes]


class _DownloadBridge(QObject):
    """Delivers progress and the result from the download thread to the UI thread."""

    progress = Signal(int, int)
    finished = Signal(str, object)  # language code, bytes or PackError


class LanguageDialog(QDialog):
    def __init__(
        self,
        store: LanguagePackStore,
        builtin: Sequence[str],
        language: UiLanguage,
        parent: QWidget | None = None,
        *,
        downloader: Downloader = download,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.builtin = tuple(builtin)
        self.ui_language = language
        self.downloader = downloader
        self.file_picker: Callable[[], str] = self._pick_file
        self.cancel_event: threading.Event | None = None  # set while a download runs
        self.bridge = _DownloadBridge(self)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.finished.connect(self._on_finished)
        self._build()
        self.refresh()

    def t(self, key: str, **values: object) -> str:
        return tr(key, self.ui_language, **values)

    def _name(self, code: str) -> str:
        return language_name(code, self.ui_language)

    def _build(self) -> None:
        t = self.t
        self.setWindowTitle(t("pack.title"))
        self.resize(620, 520)
        layout = QVBoxLayout(self)
        catalogued = bool(self.store.catalog.packs)
        hint = t("pack.hint", folder=self.store.directory) if catalogued else t("pack.no_catalog")
        self.hint = QLabel(hint)
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName(t("pack.title"))
        self.table.setHorizontalHeaderLabels(
            [t(f"pack.column.{name}") for name in ("language", "code", "size", "status")]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.table, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.install_button = QPushButton(t("pack.button.install"))
        self.file_button = QPushButton(t("pack.button.file"))
        self.remove_button = QPushButton(t("pack.button.remove"))
        self.cancel_button = QPushButton(t("button.cancel"))
        self.close_button = QPushButton(t("pack.button.close"))
        self.install_button.clicked.connect(self.install_selected)
        self.file_button.clicked.connect(self.install_from_file)
        self.remove_button.clicked.connect(self.remove_selected)
        self.cancel_button.clicked.connect(self.cancel_download)
        self.close_button.clicked.connect(self.reject)
        for button in (self.install_button, self.file_button, self.remove_button):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addWidget(self.close_button)
        layout.addLayout(row)

    # ------------------------------------------------------------------ state
    def _state(self, code: str) -> str:
        if code in self.builtin:
            return "builtin"
        return "installed" if code in self.store.installed() else "available"

    def refresh(self) -> None:
        """Show the current state; the selected language stays selected."""
        selected = self.selected()
        codes = sorted({*self.store.catalog.packs, *self.builtin}, key=self._name)
        self.codes = codes
        self.table.setRowCount(len(codes))
        for row, code in enumerate(codes):
            pack = self.store.catalog.packs.get(code)
            size = self.t("pack.size", megabytes=pack.size / 1e6) if pack else ""
            status = self.t(f"pack.status.{self._state(code)}")
            for column, value in enumerate((self._name(code), code, size, status)):
                self.table.setItem(row, column, QTableWidgetItem(value))
        if selected in codes:
            self.table.selectRow(codes.index(selected))
        self._update_buttons()

    def selected(self) -> str:
        rows = self.table.selectionModel().selectedRows()
        return self.codes[rows[0].row()] if rows else ""

    def _update_buttons(self) -> None:
        busy = self.cancel_event is not None
        code = self.selected()
        state = self._state(code) if code else ""
        self.install_button.setEnabled(not busy and state == "available")
        self.remove_button.setEnabled(not busy and state == "installed")
        self.file_button.setEnabled(not busy and bool(self.store.catalog.packs))
        self.cancel_button.setEnabled(busy)
        self.progress.setVisible(busy)

    # ------------------------------------------------------------------ actions
    def install_selected(self) -> None:
        code = self.selected()
        if not code or self.cancel_event is not None:
            return
        cancel = self.cancel_event = threading.Event()
        self.progress.setRange(0, 0)
        self.status.setText(self.t("pack.downloading", name=self._name(code)))
        self._update_buttons()
        catalog, load, bridge = self.store.catalog, self.downloader, self.bridge

        def work() -> None:
            result: bytes | PackError
            try:
                result = load(catalog, code, cancel, bridge.progress.emit)
            except PackError as exc:
                result = exc
            except RuntimeError:  # the dialog is gone; there is nobody to tell
                return
            with contextlib.suppress(RuntimeError):
                bridge.finished.emit(code, result)

        threading.Thread(target=work, name="language-download", daemon=True).start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(done)

    def _on_finished(self, code: str, result: bytes | PackError) -> None:
        cancelled = self.cancel_event is None or self.cancel_event.is_set()
        self.cancel_event = None
        try:
            if isinstance(result, PackError):
                raise result
            if cancelled:  # pressed after the last byte arrived
                raise PackError("cancelled")
            self.store.install(code, result)
        except PackError as exc:
            self.status.setText(pack_error_text(exc, self.ui_language))
        else:
            self.status.setText(self.t("pack.installed", name=self._name(code)))
        self.refresh()

    def install_from_file(self) -> None:
        chosen = self.file_picker()
        if not chosen:
            return
        try:
            code = self.store.install_file(Path(chosen), self.builtin)
        except PackError as exc:
            self.status.setText(pack_error_text(exc, self.ui_language))
        else:
            self.status.setText(self.t("pack.installed", name=self._name(code)))
        self.refresh()

    def _pick_file(self) -> str:  # pragma: no cover - native dialog
        chosen, _ = QFileDialog.getOpenFileName(
            self, self.t("pack.pick_file"), str(Path.home()), "Tesseract (*.traineddata)"
        )
        return chosen

    def remove_selected(self) -> None:
        code = self.selected()
        if not code:
            return
        try:
            self.store.remove(code)
        except PackError as exc:
            self.status.setText(pack_error_text(exc, self.ui_language))
        else:
            self.status.setText(self.t("pack.removed", name=self._name(code)))
        self.refresh()

    def cancel_download(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.status.setText(self.t("progress.cancelling"))

    def done(self, result: int) -> None:
        """Every way of closing the dialog ends here; a running download is discarded."""
        self.cancel_download()
        super().done(result)
