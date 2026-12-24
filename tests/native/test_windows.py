# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The built Windows executable at the console and started through the Windows shell (#10).

Needs ``SEARCHIFY_NATIVE_BINARY``. ``ShellExecute`` and shortcuts are what Explorer uses to
start a program with dropped files; the mouse drag itself stays a manual check
(``docs/manual-test-script.md``).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from searchify_pdf.domain.settings import Settings
from searchify_pdf.storage.settings_repository import SETTINGS_FILE_NAME, SettingsRepository
from tests import synthetic
from tests.native.support import listing, processes_below, stop, wait_until
from tests.textutil import all_text, contains_words

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(600)]  # above the waits below
BINARY = os.environ.get("SEARCHIFY_NATIVE_BINARY", "")
if sys.platform != "win32" or not Path(BINARY).is_file():
    pytest.skip("needs the built Windows executable", allow_module_level=True)

DRIVER = Path(__file__).with_name("console_driver.py")
CTRL_C, CTRL_BREAK = 0, 1


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private copy with settings beside it, and a private temporary folder."""
    folder = tmp_path / "Meine Programme für PDFs"
    folder.mkdir()
    exe = Path(shutil.copy2(BINARY, folder / "searchify pdf.exe"))
    SettingsRepository(folder).save(Settings(output_suffix="_shell"), None)
    temp = tmp_path / "temp"
    temp.mkdir()
    for name in ("TEMP", "TMP"):
        monkeypatch.setenv(name, str(temp))
    monkeypatch.delenv("SEARCHIFY_PDF_HOME")  # set by conftest; here the exe's folder counts
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    system = os.environ["SYSTEMROOT"]
    monkeypatch.setenv("PATH", f"{system}\\System32;{system}")  # hides the installed Tesseract
    yield exe
    stop(processes_below(exe))


def _temp_leftovers(tmp_path: Path) -> list[str]:
    names = [p.name for p in (tmp_path / "temp").iterdir()]
    return [n for n in names if n.startswith(("_MEI", "searchify-"))]


def _finished(app: Path, folder: Path, *copies: Path) -> None:
    """The copies exist, the application ended by itself and left nothing behind."""
    wait_until(lambda: all(c.is_file() for c in copies), app, folder, 180)
    wait_until(lambda: not processes_below(app), app, folder, 60)
    for copy in copies:
        assert contains_words(all_text(copy), ["Searchable", "invoice"]), copy
    assert not [n for n in listing(folder) if ".searchify" in n]


@pytest.mark.parametrize("event", [CTRL_C, CTRL_BREAK], ids=["ctrl-c", "ctrl-break"])
def test_console_key_cancels_cleanly(app: Path, tmp_path: Path, event: int) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    for index in range(6):
        synthetic.scanned_pdf(folder / f"scan{index}.pdf", [synthetic.ENGLISH_LINES] * 4)
    report = tmp_path / "report.json"
    command = [str(app), "--cli", "--non-interactive", "--jobs", "1", str(folder)]
    subprocess.run(
        [sys.executable, str(DRIVER), str(report), str(event), str(folder), *command],
        creationflags=subprocess.CREATE_NO_WINDOW,  # type: ignore[attr-defined]
        timeout=280,
        check=True,
    )
    result = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(result, indent=2))
    assert result["sent"], result
    assert result["code"] == 1, result
    assert "cancelling" in result["output"] and "[Cancelled]" in result["output"], result
    assert "[Failed]" not in result["output"], result
    assert result["seconds"] < 30, result
    wait_until(lambda: not processes_below(app), app, folder, 15)  # no orphaned workers
    assert not [n for n in listing(folder) if "searchify" in n], listing(folder)
    assert len(list(folder.glob("*_shell.pdf"))) < 6
    assert _temp_leftovers(tmp_path) == []


def _long_paths_enabled() -> bool:
    import winreg

    key = r"SYSTEM\CurrentControlSet\Control\FileSystem"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:  # type: ignore[attr-defined]
        return bool(winreg.QueryValueEx(handle, "LongPathsEnabled")[0])  # type: ignore[attr-defined]


@pytest.mark.parametrize("kind", ["spaces", "umlauts", "long"])
def test_shell_execute_with_files(app: Path, tmp_path: Path, kind: str) -> None:
    folder = tmp_path / {"spaces": "My old scans", "umlauts": "Jörgs Büro-Belege äöüß"}.get(
        kind, "deep"
    )
    if kind == "long":
        if not _long_paths_enabled():
            pytest.skip("LongPathsEnabled is off on this Windows")
        folder = folder.joinpath(*["a fairly long folder name for this test" for _ in range(6)])
        assert len(str(folder)) > 260
    folder.mkdir(parents=True)
    sources = [synthetic.scanned_pdf(folder / name) for name in ("Scan 1.pdf", "Prüfung.pdf")]
    os.startfile(  # type: ignore[attr-defined]  # noqa: S606 - ShellExecuteW, as Explorer does
        app, "open", subprocess.list2cmdline(map(str, sources)), str(tmp_path)
    )
    _finished(app, folder, *(s.with_name(f"{s.stem}_shell.pdf") for s in sources))
    assert not (tmp_path / SETTINGS_FILE_NAME).exists()  # beside the exe, not in the cwd
    assert _temp_leftovers(tmp_path) == []


def test_shortcut_with_files_and_a_folder(app: Path, tmp_path: Path) -> None:
    folder = tmp_path / "Über Verknüpfung"
    (folder / "nested folder").mkdir(parents=True)
    single = synthetic.scanned_pdf(folder / "Einzelne Datei.pdf")
    nested = synthetic.scanned_pdf(folder / "nested folder" / "scan.pdf")
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    link = desktop / "Searchify PDF.lnk"
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK);"
        "$s.TargetPath = $env:TARGET; $s.WorkingDirectory = $env:WORK; $s.Save()"
    )
    powershell = Path(
        os.environ["SYSTEMROOT"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )
    subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "LINK": str(link), "TARGET": str(app), "WORK": str(desktop)},
        check=True,
        timeout=120,
    )
    dropped = subprocess.list2cmdline([str(single), str(nested.parent)])
    os.startfile(link, "open", dropped)  # type: ignore[attr-defined]  # noqa: S606
    copies = [p.with_name(f"{p.stem}_shell.pdf") for p in (single, nested)]
    _finished(app, folder, *copies)
    assert listing(desktop) == [link.name]  # nothing beside the shortcut
