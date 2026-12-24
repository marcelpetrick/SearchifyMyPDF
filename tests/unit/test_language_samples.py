# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The script-aware metrics must reward right text and punish wrong text (#3)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from PIL import Image

from searchify_pdf.domain.languages import Catalog, PackError
from searchify_pdf.storage.language_packs import LanguagePackStore
from tests import language_samples
from tests.fakes_packs import MODELS, catalog_of
from tests.language_samples import SAMPLES, character_accuracy, edit_distance, word_accuracy

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fetch_test_languages.py"


def test_edit_distance() -> None:
    assert edit_distance("kitten", "sitting") == 3
    assert edit_distance("", "ab") == 2 and edit_distance("ab", "") == 2


@pytest.mark.parametrize("code", sorted(SAMPLES))
def test_perfect_reversed_and_empty_text(code: str) -> None:
    truth = SAMPLES[code].text
    assert character_accuracy(truth, truth) == 1 and word_accuracy(truth, truth) == 1
    # text extracted in the wrong direction must not pass, right-to-left or not
    backwards = "\n".join(line[::-1] for line in truth.splitlines())
    assert character_accuracy(truth, backwards) < 0.5
    assert character_accuracy(truth, "") == 0 and word_accuracy(truth, "") == 0


def test_harmless_differences_do_not_count() -> None:
    chinese = SAMPLES["chi_sim"].text
    assert character_accuracy(chinese, " ".join(chinese)) == 1  # spaces between characters
    assert character_accuracy(chinese, chinese.replace("，", ",")) == 1  # full-width comma
    hebrew = SAMPLES["heb"].text
    assert character_accuracy(hebrew, f"\u200f{hebrew}\u200e") == 1  # direction marks
    assert character_accuracy("كتاب", "كتـــاب") == 1  # stretched with tatweel
    assert character_accuracy("لا", "\ufefb") == 1  # ligature presentation form


def test_devanagari_words_keep_their_vowel_signs() -> None:
    assert language_samples.words("किराया समझौता।") == ["किराया", "समझौता"]


def test_single_errors_lower_the_score_slightly() -> None:
    truth = SAMPLES["rus"].text
    wrong = truth.replace("Договор", "Договоp")  # Latin p instead of Cyrillic er
    assert 0.98 < character_accuracy(truth, wrong) < 1
    assert 0.9 < word_accuracy(truth, wrong) < 1


@pytest.mark.parametrize("code", sorted(SAMPLES))
def test_committed_pages_are_a4_with_three_lines(code: str) -> None:
    with Image.open(language_samples.PAGE_DIR / f"{code}.png") as page:
        grey = page.convert("L")
    assert grey.size == (int(8.27 * language_samples.DPI), int(11.69 * language_samples.DPI))
    top = [
        grey.crop((0, 300 + n * 100, grey.width, 400 + n * 100)).getextrema()[0] for n in range(4)
    ]
    assert max(top[:3]) < 60 and top[3] > 200  # ink on three lines, then blank


def test_missing_packs_skip_locally_and_fail_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(language_samples, "PACK_HOME", tmp_path)
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(pytest.skip.Exception, match="fetch_test_languages"):
        language_samples.require_pack("rus")
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match="fetch_test_languages"):
        language_samples.require_pack("rus")


# -- scripts/fetch_test_languages.py --------------------------------------------------


@pytest.fixture
def fetcher(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_test_languages", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "SAMPLES", dict.fromkeys(MODELS))
    monkeypatch.setattr(
        module, "LanguagePackStore", lambda home: LanguagePackStore(home, catalog_of())
    )
    return module


def test_fetcher_downloads_only_missing_or_damaged_packs(
    fetcher: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked: list[str] = []

    def download(_catalog: Catalog, code: str, _cancel: object) -> bytes:
        asked.append(code)
        if asked.count(code) == 1 and code == "fra":
            raise PackError("download_failed", "hiccup")  # retried
        return MODELS[code]

    monkeypatch.setattr(fetcher, "download", download)
    assert fetcher.main([str(tmp_path)]) == 0
    assert asked == ["fra", "fra", "ell", "chi_sim"]
    assert fetcher.main([str(tmp_path)]) == 0 and len(asked) == 4  # cached
    LanguagePackStore(tmp_path, catalog_of()).path("ell").write_bytes(b"damaged")
    assert fetcher.main([str(tmp_path)]) == 0 and asked[4:] == ["ell"]


def test_fetcher_reports_failure_and_a_missing_catalogue(
    fetcher: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def offline(*_: object) -> bytes:
        raise PackError("download_failed", "offline")

    monkeypatch.setattr(fetcher, "download", offline)
    assert fetcher.main([str(tmp_path)]) == 1
    monkeypatch.setattr(
        fetcher, "LanguagePackStore", lambda home: LanguagePackStore(home, Catalog())
    )
    monkeypatch.delenv("CI", raising=False)
    assert fetcher.main([str(tmp_path)]) == 0
    monkeypatch.setenv("CI", "true")
    assert fetcher.main([str(tmp_path)]) == 1
