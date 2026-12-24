# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The generator of the language pack catalogue (ADR 0018), without network access."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "generate_language_catalog.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("generate_language_catalog", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = load_script()


def fake_fetch(code: str) -> bytes:
    return f"model {code}".encode()


def sha(code: str) -> str:
    return hashlib.sha256(fake_fetch(code)).hexdigest()


def test_reads_the_pins_of_the_real_fetch_script() -> None:
    pins = script.pinned_hashes(script.FETCH_SCRIPT.read_text(encoding="utf-8"))
    assert set(pins) == {"eng", "deu", "osd"}


def test_codes_are_unique_and_do_not_repeat_the_bundled_ones() -> None:
    assert len(set(script.CODES)) == len(script.CODES)
    assert not set(script.CODES) & set(script.BUNDLED)


def test_measures_size_and_hash_of_the_downloaded_bytes() -> None:
    assert script.measure("fra", fake_fetch) == (len(b"model fra"), sha("fra"))


def test_refuses_empty_and_oversized_downloads() -> None:
    with pytest.raises(ValueError):
        script.measure("fra", lambda _code: b"")
    with pytest.raises(ValueError):
        script.measure("fra", lambda _code: bytes(script.MAX_PACK_BYTES + 1))


def test_bundled_models_must_match_the_pinned_hashes() -> None:
    pins = {"eng": sha("eng"), "deu": sha("deu")}
    packs = script.collect(("eng", "deu", "fra"), pins, fake_fetch)
    assert packs["fra"] == (len(b"model fra"), sha("fra"))
    with pytest.raises(ValueError):
        script.collect(("eng", "deu"), {**pins, "deu": "0" * 64}, fake_fetch)


def test_rendered_module_is_valid_python_with_the_same_values() -> None:
    packs = {"fra": (3, "a" * 64), "deu": (2, "b" * 64)}
    namespace: dict[str, object] = {}
    exec(script.render(packs), namespace)  # noqa: S102 - our own generated text
    assert namespace["PACKS"] == packs
    assert namespace["BASE_URL"] == script.BASE_URL


def test_writes_nothing_when_a_check_fails(tmp_path: Path) -> None:
    output = tmp_path / "catalog.py"
    # the fake models can't match the real pins
    assert script.main([], fake_fetch, output) == 1

    def offline(_code: str) -> bytes:
        raise OSError("offline")

    assert script.main([], offline, output) == 1
    assert not output.exists()


def test_reads_downloaded_files_from_a_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, output = tmp_path / "packs", tmp_path / "catalog.py"
    folder.mkdir()
    for code in (*script.BUNDLED, *script.CODES):
        (folder / f"{code}.traineddata").write_bytes(fake_fetch(code))
    pins = tmp_path / "fetch.sh"
    pins.write_text(f"    [eng]={sha('eng')}\n    [deu]={sha('deu')}\n", encoding="utf-8")
    monkeypatch.setattr(script, "FETCH_SCRIPT", pins)

    def no_download(code: str) -> bytes:
        pytest.fail(f"unexpected download of {code}")

    assert script.main(["--from", str(folder)], no_download, output) == 0
    assert f'"fra": ({len(fake_fetch("fra"))}, "{sha("fra")}")' in output.read_text("utf-8")
    assert script.main(["--check", "--from", str(folder)], no_download, output) == 0
    (folder / "kor.traineddata").unlink()
    output.unlink()
    assert script.main(["--from", str(folder)], no_download, output) == 1
    assert not output.exists()


def test_check_compares_without_writing(tmp_path: Path) -> None:
    output = tmp_path / "catalog.py"
    fetch_script = tmp_path / "fetch.sh"
    fetch_script.write_text(f"    [eng]={sha('eng')}\n    [deu]={sha('deu')}\n", encoding="utf-8")
    original, script.FETCH_SCRIPT = script.FETCH_SCRIPT, fetch_script
    try:
        assert script.main(["--check"], fake_fetch, output) == 1
        assert not output.exists()
        assert script.main([], fake_fetch, output) == 0
        assert script.main(["--check"], fake_fetch, output) == 0
        output.write_text("changed", encoding="utf-8")
        assert script.main(["--check"], fake_fetch, output) == 1
        assert output.read_text(encoding="utf-8") == "changed"
    finally:
        script.FETCH_SCRIPT = original
