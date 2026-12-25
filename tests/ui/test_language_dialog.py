# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Language manager and language selection in the window, offscreen (#3, ADR 0018)."""

from __future__ import annotations

import dataclasses
import threading
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox
from pytestqt.qtbot import QtBot

from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.languages import Catalog, PackError
from searchify_pdf.domain.settings import Settings, UiLanguage
from searchify_pdf.engines.base import EngineCapabilities
from searchify_pdf.engines.language_data import BaseData
from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine
from searchify_pdf.platform.pack_download import Progress
from searchify_pdf.storage.language_packs import LanguagePackStore
from searchify_pdf.storage.settings_location import Location, SettingsHome
from searchify_pdf.storage.settings_repository import SettingsRepository
from searchify_pdf.storage.statistics import Statistics, StatisticsRepository
from searchify_pdf.ui.language_dialog import Downloader, LanguageDialog
from searchify_pdf.ui.main_window import MainWindow
from tests import synthetic
from tests.fakes import FakeEngine
from tests.fakes_packs import MODELS, catalog_of

pytestmark = pytest.mark.ui


def no_download(
    _catalog: Catalog, code: str, _cancel: threading.Event, _progress: Progress
) -> bytes:
    pytest.fail(f"unexpected download of {code}")


@pytest.fixture
def store(tmp_path: Path) -> LanguagePackStore:
    return LanguagePackStore(tmp_path / "home", catalog_of())


def make_dialog(
    qtbot: QtBot, store: LanguagePackStore, downloader: Downloader = no_download
) -> LanguageDialog:
    dialog = LanguageDialog(store, ("deu", "eng"), UiLanguage.ENGLISH, downloader=downloader)
    qtbot.addWidget(dialog)
    return dialog


def select(dialog: LanguageDialog, code: str) -> None:
    dialog.table.selectRow(dialog.codes.index(code))


def status_of(dialog: LanguageDialog, code: str) -> str:
    item = dialog.table.item(dialog.codes.index(code), 3)
    assert item is not None
    return item.text()


def test_lists_languages_and_offers_only_what_applies(
    qtbot: QtBot, store: LanguagePackStore
) -> None:
    store.install("fra", MODELS["fra"])
    dialog = make_dialog(qtbot, store)
    assert dialog.codes == ["chi_sim", "eng", "fra", "deu", "ell"]  # sorted by name
    assert not dialog.install_button.isEnabled() and not dialog.remove_button.isEnabled()
    expected = {"ell": ("not installed", True, False), "fra": ("installed", False, True)}
    expected["deu"] = ("built in", False, False)
    for code, (status, install, remove) in expected.items():
        select(dialog, code)
        assert status_of(dialog, code) == status
        assert dialog.install_button.isEnabled() is install
        assert dialog.remove_button.isEnabled() is remove
    assert str(store.directory) in dialog.hint.text()
    assert not dialog.cancel_button.isEnabled()


def test_install_downloads_verifies_and_remove_deletes(
    qtbot: QtBot, store: LanguagePackStore
) -> None:
    release = threading.Event()

    def downloader(
        _catalog: Catalog, code: str, _cancel: threading.Event, progress: Progress
    ) -> bytes:
        progress(5, 12)
        release.wait(10)
        return MODELS[code]

    dialog = make_dialog(qtbot, store, downloader)
    dialog.install_selected()  # nothing selected: ignored
    dialog.remove_selected()
    assert dialog.cancel_event is None
    select(dialog, "fra")
    dialog.install_button.click()
    qtbot.waitUntil(lambda: dialog.progress.value() == 5)
    assert dialog.status.text() == "Downloading French…"
    assert dialog.cancel_button.isEnabled() and not dialog.install_button.isEnabled()
    running = dialog.cancel_event
    dialog.install_selected()  # a second start while one is running is ignored
    assert dialog.cancel_event is running
    release.set()
    qtbot.waitUntil(lambda: dialog.cancel_event is None)
    assert store.read("fra") == MODELS["fra"]
    assert "French is installed" in dialog.status.text()
    assert dialog.selected() == "fra" and dialog.remove_button.isEnabled()
    dialog.remove_button.click()
    assert store.installed() == () and dialog.status.text() == "French was removed."
    dialog.remove_selected()  # already gone, e.g. removed by another window
    assert "is not installed" in dialog.status.text()


@pytest.mark.parametrize(
    ("result", "text"),
    [(b"tampered data", "checksum"), (PackError("download_failed", "offline"), "offline")],
)
def test_bad_downloads_install_nothing(
    qtbot: QtBot, store: LanguagePackStore, result: bytes | PackError, text: str
) -> None:
    def downloader(*_: object) -> bytes:
        if isinstance(result, PackError):
            raise result
        return result

    dialog = make_dialog(qtbot, store, downloader)
    select(dialog, "fra")
    dialog.install_selected()
    qtbot.waitUntil(lambda: dialog.cancel_event is None)
    assert text in dialog.status.text() and store.installed() == ()


@pytest.mark.parametrize("close", [False, True])
def test_cancel_and_close_discard_the_download(
    qtbot: QtBot, store: LanguagePackStore, close: bool
) -> None:
    """Even data that arrives completely after the click is not installed."""

    def downloader(
        _catalog: Catalog, code: str, cancel: threading.Event, _progress: Progress
    ) -> bytes:
        assert cancel.wait(10)
        return MODELS[code]

    dialog = make_dialog(qtbot, store, downloader)
    dialog.cancel_download()  # nothing to cancel
    assert dialog.status.text() == ""
    select(dialog, "fra")
    dialog.install_selected()
    (dialog.close_button if close else dialog.cancel_button).click()
    qtbot.waitUntil(lambda: dialog.cancel_event is None)
    assert "nothing was changed" in dialog.status.text() and store.installed() == ()


def test_download_thread_survives_a_deleted_dialog(qtbot: QtBot, store: LanguagePackStore) -> None:
    called = threading.Event()

    def downloader(*_: object) -> bytes:
        called.set()
        raise RuntimeError("Signal source has been deleted")

    dialog = make_dialog(qtbot, store, downloader)
    select(dialog, "fra")
    dialog.install_selected()
    assert called.wait(10)
    for thread in threading.enumerate():
        if thread.name == "language-download":
            thread.join(10)
    assert store.installed() == ()


def test_install_from_a_local_file(qtbot: QtBot, store: LanguagePackStore, tmp_path: Path) -> None:
    dialog = make_dialog(qtbot, store)
    dialog.file_picker = lambda: ""
    dialog.file_button.click()  # dialog dismissed
    assert dialog.status.text() == ""
    source = tmp_path / "ell.traineddata"
    source.write_bytes(MODELS["ell"])
    dialog.file_picker = lambda: str(source)
    dialog.file_button.click()
    assert status_of(dialog, "ell") == "installed" and "Greek" in dialog.status.text()
    source.write_bytes(b"not a listed file")
    dialog.file_button.click()
    assert "was rejected" in dialog.status.text()


def test_built_in_languages_cannot_be_installed_or_removed(qtbot: QtBot, tmp_path: Path) -> None:
    """The real catalogue lists the bundled languages too."""
    store = LanguagePackStore(tmp_path / "home", catalog_of({"deu": b"german model"}))
    dialog = make_dialog(qtbot, store)
    source = tmp_path / "deu.traineddata"
    source.write_bytes(b"german model")
    dialog.file_picker = lambda: str(source)
    dialog.file_button.click()
    assert "is built in" in dialog.status.text() and store.installed() == ()
    store.install("deu", b"german model")
    dialog.refresh()
    select(dialog, "deu")
    assert status_of(dialog, "deu") == "built in"
    assert not dialog.install_button.isEnabled() and not dialog.remove_button.isEnabled()


def test_without_a_catalogue_the_dialog_says_so(qtbot: QtBot, tmp_path: Path) -> None:
    dialog = make_dialog(qtbot, LanguagePackStore(tmp_path, Catalog()))
    assert "no list of additional languages" in dialog.hint.text()
    assert dialog.codes == ["eng", "deu"] and not dialog.file_button.isEnabled()


# -- window ---------------------------------------------------------------------------


def make_window(
    qtbot: QtBot, store: LanguagePackStore, settings: Settings, home: SettingsHome | None = None
) -> MainWindow:
    folder = store.directory.parent
    folder.mkdir(exist_ok=True)
    SettingsRepository(folder).save(settings, None)
    window = MainWindow(SettingsRepository(folder), FakeEngine, packs=store, home=home)
    window.message = lambda *_: QMessageBox.StandardButton.Yes
    qtbot.addWidget(window)
    return window


def test_window_offers_installed_and_marks_missing_languages(
    qtbot: QtBot, store: LanguagePackStore
) -> None:
    store.install("fra", MODELS["fra"])
    window = make_window(qtbot, store, Settings(ocr_languages=("ell", "deu", "eng")))
    labels = {code: box.text() for code, box in window.language_boxes.items()}
    assert labels == {
        "eng": "English",
        "deu": "German",
        "fra": "French",
        "ell": "Greek (not installed)",
    }
    assert not window.dirty  # the saved order is kept
    window.language_boxes["fra"].setChecked(True)
    window.language_boxes["ell"].setChecked(False)
    assert window.form_settings().ocr_languages == ("deu", "eng", "fra")
    assert window.save_settings()
    assert list(window.language_boxes) == ["eng", "deu", "fra"]


def test_manager_updates_the_choices_and_keeps_unsaved_ones(
    qtbot: QtBot, store: LanguagePackStore
) -> None:
    window = make_window(qtbot, store, Settings())
    window.language_boxes["eng"].setChecked(False)

    def use_dialog(dialog: QDialog) -> None:
        assert isinstance(dialog, LanguageDialog)
        assert dialog.builtin == ("deu", "eng")
        store.install("fra", MODELS["fra"])

    window.dialog_runner = use_dialog
    window.manage_languages_button.click()
    assert window.language_boxes["fra"].text() == "French"
    assert not window.language_boxes["fra"].isChecked()
    assert window.form_settings().ocr_languages == ("deu",) and window.dirty


def test_manager_marks_a_removed_language_as_missing(
    qtbot: QtBot, store: LanguagePackStore
) -> None:
    class PackEngine(FakeEngine):
        def capabilities(self) -> EngineCapabilities:  # like the real one: packs included
            available = ("deu", "eng", *store.installed())
            return dataclasses.replace(super().capabilities(), available_languages=available)

    store.install("fra", MODELS["fra"])
    window = make_window(qtbot, store, Settings(ocr_languages=("eng", "fra")))
    window.engine_factory = PackEngine
    window.retranslate()
    window.dialog_runner = lambda _dialog: store.remove("fra")
    window.manage_languages_button.click()
    assert window.language_boxes["fra"].text() == "French (not installed)"


def test_missing_language_is_named_in_the_result(
    qtbot: QtBot, store: LanguagePackStore, tmp_path: Path
) -> None:
    window = make_window(qtbot, store, Settings(ocr_languages=("fra",)))
    window.engine_factory = lambda: FakeEngine(ready=(Reason.LANGUAGE_MISSING, "fra"))
    window.add_paths([synthetic.scanned_pdf(tmp_path / "a.pdf")])
    window.start()
    qtbot.waitUntil(lambda: not window.running, timeout=20000)
    item = window.table.item(0, 3)
    assert item is not None and item.text().endswith("Settings: French")


def test_statistics_show_language_names(qtbot: QtBot, store: LanguagePackStore) -> None:
    window = make_window(qtbot, store, Settings(statistics_enabled=True))
    repository = StatisticsRepository(store.directory.parent)
    repository.save(Statistics(attempted=3, languages={"chi_sim": 2, "xyz": 1}))
    window.refresh_statistics()
    text = window.stats_view.toPlainText()
    assert "Chinese (simplified): 2" in text and "xyz: 1" in text and "lang." not in text


@pytest.mark.parametrize("damaged", [False, True])
def test_packs_move_with_the_settings(
    qtbot: QtBot,
    store: LanguagePackStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damaged: bool,
) -> None:
    store.install("fra", MODELS["fra"])
    app, profile = store.directory.parent, tmp_path / "profile"
    window = make_window(
        qtbot, store, Settings(), SettingsHome(app, Location.PORTABLE, app, profile)
    )
    monkeypatch.setattr(SettingsRepository, "is_writable", lambda self: self.directory != app)
    if damaged:
        store.path("fra").write_bytes(b"damaged")
    assert window.relocate_settings()
    assert window.packs.directory.parent == profile
    assert window.packs.installed() == (() if damaged else ("fra",))
    assert ("could not be moved" in window.settings_status.text()) is damaged


def test_engine_reads_the_packs_of_the_window_after_a_move(
    qtbot: QtBot, store: LanguagePackStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A settings file left in the read-only app folder must not hide the new packs."""
    app, profile = store.directory.parent, tmp_path / "profile"
    home = SettingsHome(app, Location.PORTABLE, app, profile)
    window = make_window(qtbot, store, Settings(), home)
    monkeypatch.setattr(SettingsRepository, "is_writable", lambda self: self.directory != app)
    assert window.relocate_settings() and (app / "searchify-pdf.settings.json").exists()
    window.packs.install("fra", MODELS["fra"])
    engine = window._default_engine()
    assert isinstance(engine, OcrmypdfEngine)
    engine.__dict__["_tesseract_info"] = ("5", BaseData(tmp_path, ("deu", "eng")))
    assert engine.readiness_problem(("fra",)) is None
