# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The zipped macOS application, unpacked as a user would and opened with files (#11).

Needs ``SEARCHIFY_NATIVE_APP_ZIP``. ``open -a`` makes Launch Services deliver the same open
events as a drop on the Finder or Dock icon; the mouse drag itself, Gatekeeper and app
translocation of a downloaded file stay manual (``docs/manual-test-script.md``).
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

from searchify_pdf import __version__
from searchify_pdf.domain.settings import Settings
from searchify_pdf.storage.settings_repository import SETTINGS_FILE_NAME, SettingsRepository
from tests import synthetic
from tests.native.support import listing, processes_below, stop, wait_until
from tests.textutil import all_text, contains_words

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(600)]  # above the waits below
ARCHIVE = os.environ.get("SEARCHIFY_NATIVE_APP_ZIP", "")
if sys.platform != "darwin" or not Path(ARCHIVE).is_file():
    pytest.skip("needs the zipped macOS application", allow_module_level=True)


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # ``open`` hands this environment to the application. A user's has neither of these: the
    # settings beside the bundle and its own language data must count.
    monkeypatch.delenv("SEARCHIFY_PDF_HOME")  # set by conftest
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    folder = tmp_path / "Programme für PDFs"
    folder.mkdir()
    subprocess.run(["ditto", "-x", "-k", ARCHIVE, str(folder)], check=True)
    SettingsRepository(folder).save(Settings(output_suffix="_mac"), None)
    bundle = folder / "Searchify PDF.app"
    yield bundle
    stop(processes_below(bundle))


def _verify_signature(app: Path) -> None:
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def _open(app: Path, *paths: Path) -> None:
    subprocess.run(["open", "-a", str(app), *map(str, paths)], check=True, timeout=60)


def test_bundle_metadata_and_signature(app: Path) -> None:
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == "it.marcelpetrick.searchify-pdf"
    assert info["CFBundleShortVersionString"] == info["CFBundleVersion"] == __version__
    assert "LSBackgroundOnly" not in info
    types = {t["LSItemContentTypes"][0]: t for t in info["CFBundleDocumentTypes"]}
    assert set(types) == {"com.adobe.pdf", "public.folder"}
    assert {t["LSHandlerRank"] for t in types.values()} == {"Alternate"}
    _verify_signature(app)
    done = subprocess.run(
        [str(app / "Contents" / "MacOS" / info["CFBundleExecutable"]), "--version"],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert __version__ in done.stdout


def test_open_with_files_and_a_folder(app: Path, tmp_path: Path) -> None:
    folder = tmp_path / "Belege für Jörg"
    (folder / "nested").mkdir(parents=True)
    first = synthetic.scanned_pdf(folder / "Scan 1.pdf")
    second = synthetic.scanned_pdf(folder / "Prüfung.pdf")
    nested = synthetic.scanned_pdf(folder / "nested" / "scan.pdf")
    _open(app, first, second, nested.parent)
    copies = [p.with_name(f"{p.stem}_mac.pdf") for p in (first, second, nested)]
    wait_until(lambda: all(c.is_file() for c in copies), app, folder, 240)
    wait_until(lambda: not processes_below(app), app, folder, 60)  # background launch ends
    for copy in copies:
        assert contains_words(all_text(copy), ["Searchable", "invoice"]), copy
    assert not [n for n in listing(folder) if ".searchify" in n]
    assert sorted(p.name for p in app.parent.iterdir()) == [app.name, SETTINGS_FILE_NAME]
    _verify_signature(app)  # nothing was written into the bundle


def test_open_event_reaches_the_running_application(app: Path, tmp_path: Path) -> None:
    folder = tmp_path / "docs"
    folder.mkdir()
    source = synthetic.scanned_pdf(folder / "late.pdf")
    _open(app)
    wait_until(lambda: bool(processes_below(app)), app, folder, 60)
    main = processes_below(app)[0]
    with pytest.raises(AssertionError, match="timeout"):  # opened without files: stays open
        wait_until(lambda: not main.is_running(), tmp_path / "nothing", folder, 8)
    _open(app, source)
    copy = folder / "late_mac.pdf"
    wait_until(copy.is_file, app, folder, 180)
    assert contains_words(all_text(copy), ["Searchable", "invoice"])
    assert main.is_running()  # the same instance did it and its window stays
