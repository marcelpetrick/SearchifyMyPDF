# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Language registry, pack store, download and per-run folder (#3, ADR 0018); offline."""

from __future__ import annotations

import errno
import http.client
import io
import os
import ssl
import sys
import threading
import types
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from searchify_pdf import __version__
from searchify_pdf.domain import languages
from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.languages import Catalog, PackError, load_catalog
from searchify_pdf.domain.settings import LANGUAGE_PATTERN, UiLanguage
from searchify_pdf.engines.language_data import BaseData, build_folder
from searchify_pdf.i18n import MESSAGES, language_name, pack_error_text, reason_text, tr
from searchify_pdf.platform import pack_download
from searchify_pdf.platform.pack_download import HttpsOnlyRedirects, download, open_https
from searchify_pdf.storage import language_packs
from searchify_pdf.storage.language_packs import FOLDER_NAME, LanguagePackStore
from tests.fakes_packs import BASE_URL, MODELS, catalog_of
from tests.unit.test_language_catalog_script import script

CATALOG_MODULE = "searchify_pdf.domain.language_catalog"


@pytest.fixture
def store(tmp_path: Path) -> LanguagePackStore:
    return LanguagePackStore(tmp_path, catalog_of())


def files(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.rglob("*") if path.is_file())


def error_of(action: Callable[[], object]) -> PackError:
    with pytest.raises(PackError) as info:
        action()
    return info.value


# -- registry -------------------------------------------------------------------------


def test_catalogue_is_read_from_the_generated_module(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType(CATALOG_MODULE)
    module.BASE_URL = BASE_URL  # type: ignore[attr-defined]
    module.PACKS = {"fra": (3, "a" * 64)}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, CATALOG_MODULE, module)
    catalog = load_catalog()
    assert catalog.pack("fra").size == 3 and catalog.pack("fra").sha256 == "a" * 64
    assert catalog.url(catalog.pack("fra")) == f"{BASE_URL}/fra.traineddata"


def test_without_a_generated_catalogue_nothing_is_installable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setitem(sys.modules, CATALOG_MODULE, None)  # the import fails
    assert load_catalog() == Catalog()
    store = LanguagePackStore(tmp_path)
    assert store.installed() == ()
    source = tmp_path / "fra.traineddata"
    source.write_bytes(MODELS["fra"])
    assert error_of(lambda: store.install_file(source)).code == "unknown_file"


def test_the_generated_catalogue_is_complete() -> None:
    packs = load_catalog().packs
    assert set(packs) == {*script.CODES, *script.BUNDLED}
    assert all(100_000 < pack.size < script.MAX_PACK_BYTES for pack in packs.values())
    assert len({pack.sha256 for pack in packs.values()}) == len(packs)


def test_every_offered_language_is_translated_and_a_valid_setting() -> None:
    assert script.BUNDLED == languages.BUNDLED
    for code in (*script.CODES, *script.BUNDLED):
        assert f"lang.{code}" in MESSAGES
        assert LANGUAGE_PATTERN.fullmatch(code)


def test_messages_name_the_languages() -> None:
    assert language_name("fra", UiLanguage.GERMAN) == "Französisch"
    assert language_name("xyz") == "xyz"
    assert reason_text(Reason.LANGUAGE_MISSING, "fra+xyz").endswith("Settings: French, xyz")
    assert reason_text(Reason.LANGUAGE_MISSING, "") == tr("reason.language_missing")
    assert "exit code" not in reason_text(Reason.ENGINE_FAILED, "exit code 7")
    assert "Französisch" in pack_error_text(PackError("not_installed", "fra"), UiLanguage.GERMAN)


# -- store ----------------------------------------------------------------------------


def test_install_read_and_remove(store: LanguagePackStore) -> None:
    assert store.installed() == ()
    store.install("fra", MODELS["fra"])
    store.install("chi_sim", MODELS["chi_sim"])
    assert store.installed() == ("chi_sim", "fra")
    assert store.read("fra") == MODELS["fra"]
    assert files(store.directory) == ["chi_sim.traineddata", "fra.traineddata"]
    assert store.directory.name == FOLDER_NAME
    store.remove("fra")
    assert store.installed() == ("chi_sim",)
    assert error_of(lambda: store.remove("fra")).code == "not_installed"
    assert error_of(lambda: store.read("fra")).code == "not_installed"


@pytest.mark.parametrize("data", [b"", b"french modeL", b"french model+"])
def test_data_that_fails_the_checksum_is_never_written(
    store: LanguagePackStore, data: bytes
) -> None:
    assert error_of(lambda: store.install("fra", data)).code == "checksum_mismatch"
    assert not store.directory.exists()


@pytest.mark.parametrize("code", ["xyz", "../../evil", ""])
def test_only_catalogued_names_are_touched(store: LanguagePackStore, code: str) -> None:
    assert error_of(lambda: store.install(code, b"x")).code == "unknown_language"
    assert error_of(lambda: store.remove(code)).code == "unknown_language"
    assert error_of(lambda: store.read(code)).code == "not_installed"


def test_local_file_is_identified_by_content(store: LanguagePackStore, tmp_path: Path) -> None:
    source = tmp_path / "download (1).bin"  # the name says nothing
    source.write_bytes(MODELS["ell"])  # as long as the French model
    assert store.install_file(source) == "ell"
    assert store.read("ell") == MODELS["ell"] and source.exists()
    source.write_bytes(MODELS["ell"] + b"x")
    rejected = error_of(lambda: store.install_file(source))
    assert (rejected.code, rejected.detail) == ("unknown_file", source.name)
    assert error_of(lambda: store.install_file(tmp_path / "gone")).code == "unreadable"


def test_a_damaged_pack_is_never_used(store: LanguagePackStore) -> None:
    store.install("fra", MODELS["fra"])
    store.path("fra").write_bytes(b"french MODEL")
    assert error_of(lambda: store.read("fra")).code == "checksum_mismatch"


@pytest.mark.parametrize(
    ("number", "code"),
    [
        (errno.EROFS, "read_only"),
        (errno.EACCES, "permission_denied"),
        (errno.ENOSPC, "disk_full"),
        (errno.EIO, "write_failed"),
    ],
)
def test_write_problems_have_a_translated_reason(
    store: LanguagePackStore, monkeypatch: pytest.MonkeyPatch, number: int, code: str
) -> None:
    store.install("fra", MODELS["fra"])

    def fail(*_: object, **__: object) -> None:
        raise OSError(number, "refused")

    monkeypatch.setattr(language_packs, "atomic_write_bytes", fail)
    monkeypatch.setattr(Path, "unlink", fail)
    install = error_of(lambda: store.install("ell", MODELS["ell"]))
    remove = error_of(lambda: store.remove("fra"))
    monkeypatch.undo()
    for error in (install, remove):
        assert error.code == code
        assert str(store.directory) in pack_error_text(error)


def test_interrupted_write_leaves_nothing_behind(
    store: LanguagePackStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(os, "replace", fail)
    assert error_of(lambda: store.install("fra", MODELS["fra"])).code == "disk_full"
    assert files(store.directory) == []


def test_only_old_leftovers_of_a_killed_write_are_removed(store: LanguagePackStore) -> None:
    store.directory.mkdir()
    old = store.directory / ".fra.traineddata.aaaa.tmp"
    recent = store.directory / ".ell.traineddata.bbbb.tmp"
    for leftover in (old, recent):
        leftover.write_bytes(b"partial")
    os.utime(old, (1, 1))
    store.install("fra", MODELS["fra"])
    assert files(store.directory) == [recent.name, "fra.traineddata"]


def test_error_text_and_details(store: LanguagePackStore, tmp_path: Path) -> None:
    bare, detailed = PackError("unreadable"), PackError("unreadable", "no access")
    assert (str(bare), bare.code, bare.detail) == ("unreadable", "unreadable", "")
    assert (str(detailed), detailed.detail) == ("unreadable: no access", "no access")
    gone = tmp_path / "gone.traineddata"
    assert "gone.traineddata" in error_of(lambda: store.install_file(gone)).detail
    assert error_of(lambda: store.install("fra", b"x")).detail == "fra"
    assert error_of(lambda: store.remove("fra")).detail == "fra"
    source = tmp_path / "built-in"
    source.write_bytes(MODELS["fra"])
    refused = error_of(lambda: store.install_file(source, builtin=("eng", "fra")))
    assert (refused.code, refused.detail) == ("built_in", "fra")
    assert store.installed() == ()


def test_local_files_are_read_in_binary_and_only_as_far_as_needed(
    store: LanguagePackStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    largest = max(len(model) for model in MODELS.values())
    asked: list[tuple[str, int]] = []

    class Endless(io.BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            asked.append(("read", size or 0))
            return b"x" * (size or 0)

    def fake_open(_path: Path, mode: str = "r") -> Endless:
        asked.append((mode, 0))
        return Endless()

    monkeypatch.setattr(Path, "open", fake_open)
    error = error_of(lambda: store.install_file(tmp_path / "huge"))
    assert error.code == "unknown_file"
    assert asked == [("rb", 0), ("read", largest + 1)]  # one byte more shows "too long"
    asked.clear()
    empty = LanguagePackStore(tmp_path, Catalog())
    assert error_of(lambda: empty.install_file(tmp_path / "huge")).code == "unknown_file"
    assert asked == [("rb", 0), ("read", 1)]


def test_the_folder_is_created_with_its_parents(tmp_path: Path) -> None:
    nested = LanguagePackStore(tmp_path / "profile" / "app", catalog_of())
    nested.install("fra", MODELS["fra"])
    nested.install("ell", MODELS["ell"])  # the folder exists now
    assert nested.installed() == ("ell", "fra")


def test_leftovers_are_kept_for_an_hour_and_never_stop_an_installation(
    store: LanguagePackStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.directory.mkdir()
    ages = {"exact": 3600, "older": 3601, "stuck": 9999}
    paths = {age: store.directory / f".fra.traineddata.{age}.tmp" for age in ages}
    now = 2_000_000_000
    for name, path in paths.items():
        path.write_bytes(b"partial")
        os.utime(path, (now - ages[name], now - ages[name]))
    monkeypatch.setattr(language_packs.time, "time", lambda: float(now))
    unlink = Path.unlink

    def refuse_one(path: Path, missing_ok: bool = False) -> None:
        if path == paths["stuck"]:
            raise PermissionError("in use")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse_one)
    store.install("fra", MODELS["fra"])
    assert store.installed() == ("fra",)
    assert paths["exact"].exists() and paths["stuck"].exists() and not paths["older"].exists()


def test_adopt_copies_only_what_is_missing(store: LanguagePackStore, tmp_path: Path) -> None:
    store.install("fra", MODELS["fra"])
    store.install("ell", MODELS["ell"])
    target = LanguagePackStore(tmp_path / "profile", store.catalog)
    target.install("fra", MODELS["fra"])
    before = target.path("fra").stat().st_mtime_ns
    target.adopt(store)
    assert target.installed() == ("ell", "fra")
    assert target.path("fra").stat().st_mtime_ns == before
    assert store.installed() == ("ell", "fra")  # the source is left alone


def test_adopt_takes_every_intact_pack_along(store: LanguagePackStore, tmp_path: Path) -> None:
    for code in ("chi_sim", "ell", "fra"):
        store.install(code, MODELS[code])
    store.path("ell").write_bytes(b"damaged")
    target = LanguagePackStore(tmp_path / "profile", store.catalog)
    target.install("chi_sim", MODELS["chi_sim"])  # one that is already there comes first
    error = error_of(lambda: target.adopt(store))
    assert (error.code, error.detail) == ("checksum_mismatch", "ell")
    assert target.installed() == ("chi_sim", "fra")


# -- download -------------------------------------------------------------------------


class Response(io.BytesIO):
    """Hands out chunks of five bytes and calls ``after`` following each read."""

    def __init__(self, data: bytes, after: Callable[[], None] = lambda: None) -> None:
        super().__init__(data)
        self.after = after
        self.reads = 0

    def read(self, size: int | None = -1, /) -> bytes:
        self.reads += 1
        chunk = super().read(5)
        self.after()
        return chunk


def test_download_is_a_generic_https_request_with_progress() -> None:
    seen: list[urllib.request.Request] = []
    steps: list[tuple[int, int]] = []

    def opener(request: urllib.request.Request) -> Response:
        seen.append(request)
        return Response(MODELS["fra"])

    def progress(done: int, total: int) -> None:
        steps.append((done, total))

    data = download(catalog_of(), "fra", threading.Event(), progress, opener)
    assert data == MODELS["fra"]
    assert steps == [(5, 12), (10, 12), (12, 12)]
    assert seen[0].full_url == f"{BASE_URL}/fra.traineddata" and seen[0].get_method() == "GET"
    assert dict(seen[0].header_items()) == {"User-agent": f"searchify-pdf/{__version__}"}


def test_download_stops_just_after_the_catalogued_size() -> None:
    response = Response(b"x" * 1000)
    error = error_of(
        lambda: download(catalog_of(), "fra", threading.Event(), opener=lambda _r: response)
    )
    assert error.code == "checksum_mismatch"
    assert response.reads == 3 and response.closed  # 15 of 1000 bytes for a 12-byte pack


def test_connection_lost_during_the_download_is_not_called_a_bad_checksum() -> None:
    """http.client ends a body that is cut short like a complete one."""
    response = Response(MODELS["fra"][:7])
    error = error_of(
        lambda: download(catalog_of(), "fra", threading.Event(), opener=lambda _r: response)
    )
    assert (error.code, error.detail) == ("download_failed", "7 of 12 bytes")


@pytest.mark.parametrize("reads", [1, 4])  # during the transfer; with the final empty read
def test_download_can_be_cancelled(reads: int) -> None:
    cancel = threading.Event()

    def after() -> None:
        if response.reads == reads:
            cancel.set()

    response = Response(MODELS["fra"], after)
    error = error_of(lambda: download(catalog_of(), "fra", cancel, opener=lambda _r: response))
    assert error.code == "cancelled"
    assert response.reads == reads and response.closed


@pytest.mark.parametrize(
    ("failure", "text"),
    [
        (urllib.error.URLError("offline"), "offline"),
        (urllib.error.HTTPError("u", 404, "Not Found", http.client.HTTPMessage(), None), "404"),
        (TimeoutError(), "TimeoutError"),
        (http.client.IncompleteRead(b""), "IncompleteRead"),
    ],
)
def test_download_failures_become_one_reason(failure: Exception, text: str) -> None:
    def opener(_request: object) -> Response:
        raise failure

    error = error_of(lambda: download(catalog_of(), "fra", threading.Event(), opener=opener))
    assert error.code == "download_failed" and text in error.detail


def test_download_refuses_other_languages_and_plain_http() -> None:
    def opener(_request: object) -> Response:
        pytest.fail("no request may be sent")

    cancel = threading.Event()
    other = error_of(lambda: download(catalog_of(), "xyz", cancel, opener=opener))
    assert other.code == "unknown_language"
    insecure = catalog_of(base_url="http://packs.invalid")
    plain = error_of(lambda: download(insecure, "fra", cancel, opener=opener))
    assert plain.code == "download_failed"


def test_redirects_stay_on_https() -> None:
    handler = HttpsOnlyRedirects()
    request = urllib.request.Request("https://packs.invalid/fra.traineddata")
    headers = http.client.HTTPMessage()
    followed = handler.redirect_request(
        request, io.BytesIO(), 302, "Found", headers, "https://files.invalid/fra"
    )
    assert followed is not None and followed.full_url == "https://files.invalid/fra"
    with pytest.raises(urllib.error.URLError, match="insecure"):
        handler.redirect_request(
            request, io.BytesIO(), 302, "Found", headers, "http://files.invalid/fra"
        )


def test_connection_uses_the_verified_system_store(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class Opener:
        def open(self, request: object, timeout: float) -> Response:
            seen.update(request=request, timeout=timeout)
            return Response(b"")

    def build_opener(*handlers: object) -> Opener:
        seen["handlers"] = handlers
        return Opener()

    monkeypatch.setattr(pack_download.urllib.request, "build_opener", build_opener)
    request = urllib.request.Request("https://packs.invalid/fra.traineddata")
    open_https(request)
    https, redirects = seen["handlers"]
    context = https._context
    assert isinstance(context, ssl.SSLContext) and isinstance(redirects, HttpsOnlyRedirects)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert seen["request"] is request and seen["timeout"] == pack_download.TIMEOUT_SECONDS


# -- per-run folder -------------------------------------------------------------------


@pytest.fixture
def base(tmp_path: Path) -> BaseData:
    folder = tmp_path / "bundle"
    (folder / "configs").mkdir(parents=True)
    (folder / "configs" / "hocr").write_text("tessedit_create_hocr 1\n")
    for name in ("eng", "deu", "osd"):
        (folder / f"{name}.traineddata").write_bytes(name.encode())
    return BaseData(folder, ("deu", "eng"))


def test_bundled_languages_need_no_copy(
    tmp_path: Path, base: BaseData, store: LanguagePackStore
) -> None:
    assert build_folder(tmp_path, ("deu", "eng"), base, store) is None
    assert not (tmp_path / "tessdata").exists()


@pytest.mark.parametrize("orientation", [False, True])
def test_folder_has_exactly_the_needed_models(
    tmp_path: Path, base: BaseData, store: LanguagePackStore, orientation: bool
) -> None:
    store.install("fra", MODELS["fra"])
    store.install("ell", MODELS["ell"])
    folder = build_folder(tmp_path, ("fra", "eng"), base, store, orientation=orientation)
    assert folder is not None
    extra = ["osd.traineddata"] if orientation else []
    assert files(folder) == ["eng.traineddata", "fra.traineddata", "hocr", *extra]
    copy = folder / "fra.traineddata"
    assert not copy.is_symlink() and copy.stat().st_nlink == 1
    copy.write_bytes(b"tampered inside the sandbox")
    assert store.read("fra") == MODELS["fra"]  # the installed pack is unaffected


def test_folder_without_orientation_data_or_configs(
    tmp_path: Path, store: LanguagePackStore
) -> None:
    bare = tmp_path / "bare"
    bare.mkdir()
    store.install("fra", MODELS["fra"])
    folder = build_folder(tmp_path, ("fra",), BaseData(bare, ()), store, orientation=True)
    assert folder is not None and files(folder) == ["fra.traineddata"]


def test_missing_and_damaged_packs_are_reported(
    tmp_path: Path, base: BaseData, store: LanguagePackStore
) -> None:
    first, second = tmp_path / "1", tmp_path / "2"
    first.mkdir()
    second.mkdir()
    missing = error_of(lambda: build_folder(first, ("eng", "fra"), base, store))
    assert (missing.code, missing.detail) == ("not_installed", "fra")
    store.directory.mkdir()
    store.path("fra").write_bytes(b"?")
    damaged = error_of(lambda: build_folder(second, ("eng", "fra"), base, store))
    assert (damaged.code, damaged.detail) == ("checksum_mismatch", "fra")
    no_base = error_of(lambda: build_folder(tmp_path, ("fra",), BaseData(None, ()), store))
    assert (no_base.code, no_base.detail) == ("not_installed", "tessdata")
