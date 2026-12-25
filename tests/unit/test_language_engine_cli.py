# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Language packs in the engine adapter and on the command line (#3, ADR 0018)."""

from __future__ import annotations

import errno
import io
import json
import os
import shutil
import signal
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from searchify_pdf.cli import main as cli
from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.languages import Catalog, PackError
from searchify_pdf.engines import ocrmypdf_engine
from searchify_pdf.engines.base import EngineRequest, OcrMode
from searchify_pdf.engines.language_data import BaseData, build_folder
from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine
from searchify_pdf.storage import language_packs
from searchify_pdf.storage.language_packs import LanguagePackStore
from searchify_pdf.storage.settings_location import Location, SettingsHome
from tests import synthetic
from tests.fakes import FakeEngine
from tests.fakes_packs import MODELS, catalog_of

# -- engine ---------------------------------------------------------------------------

SHOW_LANGUAGE_DATA = """
import json, os, pathlib, sys
folder = pathlib.Path(os.environ["TESSDATA_PREFIX"])
print(json.dumps([str(folder), sorted(p.name for p in folder.glob("*.traineddata"))]))
sys.exit(7)
"""


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "base"
    folder.mkdir()
    for name in ("eng", "deu", "osd"):
        (folder / f"{name}.traineddata").write_bytes(name.encode())
    monkeypatch.setenv("TESSDATA_PREFIX", str(folder))
    return folder


def engine_with(store: LanguagePackStore | None, base: Path) -> OcrmypdfEngine:
    engine = OcrmypdfEngine(command=lambda: [sys.executable, "-c", SHOW_LANGUAGE_DATA], packs=store)
    # what probing Tesseract would find
    engine.__dict__["_tesseract_info"] = ("5", BaseData(base, ("deu", "eng")))
    return engine


def seen_by_worker(engine: OcrmypdfEngine, tmp_path: Path, *codes: str) -> tuple[Path, list[str]]:
    request = EngineRequest(
        tmp_path / "a.pdf", tmp_path / "b.pdf", codes, OcrMode.PRESERVE_TEXT, rotate_pages=True
    )
    detail = engine.run(request, threading.Event()).detail
    folder, names = json.loads(detail[detail.index("[") :])
    return Path(folder), names


def test_worker_gets_private_copies_only_when_a_pack_is_needed(tmp_path: Path, base: Path) -> None:
    store = LanguagePackStore(tmp_path / "home", catalog_of())
    store.install("fra", MODELS["fra"])
    engine = engine_with(store, base)
    folder, names = seen_by_worker(engine, tmp_path, "eng", "fra")
    assert names == ["eng.traineddata", "fra.traineddata", "osd.traineddata"]
    assert folder.parent.name.startswith("searchify-ocr-") and not folder.exists()
    assert seen_by_worker(engine, tmp_path, "eng", "deu")[0] == base
    assert seen_by_worker(engine_with(None, base), tmp_path, "eng")[0] == base


@pytest.mark.skipif(os.name == "nt", reason="folder permissions are a POSIX matter")
def test_the_private_copy_of_read_only_data_can_be_removed(tmp_path: Path, base: Path) -> None:
    configs = base / "configs"
    configs.mkdir()
    (configs / "hocr").write_text("tessedit_create_hocr 1\n")
    store = LanguagePackStore(tmp_path / "home", catalog_of())
    store.install("fra", MODELS["fra"])
    work = tmp_path / "work"
    work.mkdir()
    configs.chmod(0o555)  # as in an immutable system or a read-only image
    try:
        assert build_folder(work, ("eng", "fra"), BaseData(base, ("eng",)), store) is not None
    finally:
        configs.chmod(0o755)
    assert (work / "tessdata" / "configs" / "hocr").is_file()
    shutil.rmtree(work)  # fails when the copy is read-only as well


def test_readiness_names_every_missing_language(tmp_path: Path, base: Path) -> None:
    store = LanguagePackStore(tmp_path / "home", catalog_of())
    engine = engine_with(store, base)
    missing = (Reason.LANGUAGE_MISSING, "fra+xyz")
    assert engine.readiness_problem(("eng", "fra", "xyz")) == missing
    store.install("fra", MODELS["fra"])  # noticed without restarting
    assert engine.readiness_problem(("eng", "fra")) is None
    capabilities = engine.capabilities()
    assert capabilities.available_languages == ("deu", "eng", "fra")
    assert capabilities.builtin_languages == ("deu", "eng")


@pytest.mark.parametrize(
    ("number", "reason"),
    [(errno.ENOSPC, Reason.DISK_FULL), (errno.EIO, Reason.WRITE_FAILED)],
)
def test_failing_copies_are_reported(
    tmp_path: Path, base: Path, monkeypatch: pytest.MonkeyPatch, number: int, reason: Reason
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise OSError(number, "refused")

    monkeypatch.setattr(ocrmypdf_engine, "build_folder", fail)
    engine = engine_with(LanguagePackStore(tmp_path, catalog_of()), base)
    request = EngineRequest(tmp_path / "a", tmp_path / "b", ("fra",), OcrMode.PRESERVE_TEXT)
    assert engine.run(request, threading.Event()).reason is reason


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX shell script as Tesseract")
def test_system_language_folder_is_found_without_the_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "system data"
    folder.mkdir()
    fake = tmp_path / "tesseract"
    fake.write_text(
        '#!/bin/sh\nif [ "$1" = --version ]; then echo "tesseract 5.5.3"; else\n'
        f"echo 'List of available languages in \"{folder}/\" (2):'; echo eng; echo osd; fi\n"
    )
    fake.chmod(0o755)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    info = OcrmypdfEngine(tesseract=str(fake))._tesseract_info
    assert info == ("5.5.3", BaseData(folder, ("eng",)))


# -- command line ---------------------------------------------------------------------

Downloader = Callable[[Catalog, str, threading.Event], bytes]


@pytest.fixture
def home(_isolated_app_home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(language_packs, "load_catalog", catalog_of)
    return _isolated_app_home


def no_download(_catalog: Catalog, code: str, _cancel: threading.Event) -> bytes:
    pytest.fail(f"unexpected download of {code}")


def run(*argv: str, downloader: Downloader = no_download) -> tuple[int, str]:
    out = io.StringIO()
    code = cli.main(
        list(argv),
        stdin=io.StringIO(),
        stdout=out,
        engine_factory=FakeEngine,
        pack_downloader=downloader,
    )
    return code, out.getvalue()


def test_install_list_and_remove(home: Path) -> None:
    code, out = run(
        "--install-language", "fra+ell+fra", downloader=lambda _c, name, _e: MODELS[name]
    )
    assert code == cli.EXIT_OK and out.count("is installed") == 2
    assert LanguagePackStore(home).installed() == ("ell", "fra")
    code, out = run("--list-languages")
    states = {line.split()[0]: line for line in out.splitlines()}
    assert code == cli.EXIT_OK and list(states) == ["chi_sim", "deu", "ell", "eng", "fra"]
    assert states["fra"].endswith("  installed") and "French" in states["fra"]
    assert states["chi_sim"].endswith("not installed") and "MB" in states["chi_sim"]
    assert states["deu"].endswith("built in") and "MB" not in states["deu"]
    code, out = run("--remove-language", "fra", "--ui-language", "de")
    assert code == cli.EXIT_OK and "Französisch wurde entfernt" in out
    assert LanguagePackStore(home).installed() == ("ell",)


def test_install_from_file_is_offline_and_verified(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "some.traineddata"
    source.write_bytes(MODELS["ell"])
    assert run("--install-language-file", str(source))[0] == cli.EXIT_OK
    assert LanguagePackStore(home).installed() == ("ell",)
    source.write_bytes(b"something else")
    assert run("--install-language-file", str(source))[0] == cli.EXIT_FAILED
    assert "some.traineddata" in capsys.readouterr().err


def test_a_typo_is_a_usage_error_and_changes_nothing(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("--install-language", "fra+xyz")[0] == cli.EXIT_USAGE
    assert "xyz" in capsys.readouterr().err
    assert not LanguagePackStore(home).directory.exists()


def test_built_in_languages_need_no_pack(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real catalogue lists the bundled languages too."""
    models = {**MODELS, "deu": b"german model"}
    monkeypatch.setattr(language_packs, "load_catalog", lambda: catalog_of(models))
    assert run("--install-language", "fra+deu")[0] == cli.EXIT_FAILED
    assert "is built in" in capsys.readouterr().err
    source = tmp_path / "x.traineddata"
    source.write_bytes(models["deu"])
    assert run("--install-language-file", str(source))[0] == cli.EXIT_FAILED
    assert "is built in" in capsys.readouterr().err
    assert not LanguagePackStore(home).directory.exists()
    LanguagePackStore(home).install("deu", models["deu"])  # e.g. before the engine had it
    line = next(x for x in run("--list-languages")[1].splitlines() if x.startswith("deu"))
    assert line.endswith("built in")


def test_failed_downloads_are_reported(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def offline(*_: object) -> bytes:
        raise PackError("download_failed", "offline")

    assert run("--install-language", "fra", downloader=offline)[0] == cli.EXIT_FAILED
    assert "offline" in capsys.readouterr().err
    tampered = run("--install-language", "fra", downloader=lambda *_: b"tampered")
    assert tampered[0] == cli.EXIT_FAILED and "checksum" in capsys.readouterr().err
    assert LanguagePackStore(home).installed() == ()


def test_ctrl_c_cancels_the_download(home: Path) -> None:
    def interrupted(_catalog: Catalog, _code: str, cancel: threading.Event) -> bytes:
        signal.raise_signal(signal.SIGINT)
        assert cancel.is_set()
        raise PackError("cancelled")

    assert run("--install-language", "fra", downloader=interrupted)[0] == cli.EXIT_FAILED
    assert LanguagePackStore(home).installed() == ()


def test_listing_without_a_catalogue_says_so(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(language_packs, "load_catalog", Catalog)
    code, out = run("--list-languages")
    assert code == cli.EXIT_OK and "no list of additional languages" in out


def test_summary_names_the_missing_language(home: Path, tmp_path: Path) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    out = io.StringIO()
    code = cli.main(
        ["--cli", str(src)],
        stdin=io.StringIO(),
        stdout=out,
        engine_factory=lambda: FakeEngine(ready=(Reason.LANGUAGE_MISSING, "fra")),
    )
    assert code == cli.EXIT_FAILED
    assert "not installed; install or deselect it in Settings: French" in out.getvalue()


def test_profile_opt_in_takes_the_packs_along(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from searchify_pdf.domain.settings import Settings

    app, profile = tmp_path / "app", tmp_path / "profile"
    LanguagePackStore(app).install("fra", MODELS["fra"])
    where = SettingsHome(app, Location.PORTABLE, app, profile)
    assert cli.store_in_profile(Settings(), where, io.StringIO()) == cli.EXIT_OK
    assert LanguagePackStore(profile).installed() == ("fra",)
    LanguagePackStore(profile).remove("fra")
    LanguagePackStore(app).path("fra").write_bytes(b"damaged")
    assert cli.store_in_profile(Settings(), where, io.StringIO()) == cli.EXIT_FAILED
    assert "could not be moved along" in capsys.readouterr().err
