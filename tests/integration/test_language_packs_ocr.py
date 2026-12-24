# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Real OCR with installed language packs (#3, ADR 0018).

The first part needs no download: the pinned German model plays the installed pack beside
a base folder that only has English. The second part measures one language per script
family with its real pack; it skips when the pack is not cached, and fails in CI.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import shutil
import tempfile
import threading
from pathlib import Path

import pytest

from searchify_pdf.application.workflow import BatchRunner
from searchify_pdf.domain.jobs import Outcome, Reason
from searchify_pdf.domain.languages import Catalog
from searchify_pdf.domain.settings import Settings
from searchify_pdf.domain.text_quality import Verdict
from searchify_pdf.engines.base import EngineRequest, OcrMode
from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine
from searchify_pdf.engines.pdf_inspect import inspect_pdf
from searchify_pdf.storage.language_packs import LanguagePackStore
from tests import language_samples, quality, synthetic
from tests.textutil import all_text

pytestmark = pytest.mark.ocr


@pytest.fixture
def german_pack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LanguagePackStore:
    """German installed as a pack; Tesseract's own folder has English and osd only."""
    real = Path(os.environ["TESSDATA_PREFIX"])
    base = tmp_path / "base"
    base.mkdir()
    for name in ("eng", "osd"):
        shutil.copyfile(real / f"{name}.traineddata", base / f"{name}.traineddata")
    shutil.copytree(real / "configs", base / "configs")
    monkeypatch.setenv("TESSDATA_PREFIX", str(base))
    model = (real / "deu.traineddata").read_bytes()
    entry = (len(model), hashlib.sha256(model).hexdigest())
    store = LanguagePackStore(tmp_path / "home", Catalog.build("https://x.invalid", {"deu": entry}))
    store.install("deu", model)
    return store


def test_installed_and_bundled_languages_work_together(
    tmp_path: Path, german_pack: LanguagePackStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Umlauts prove that the pack is used; the worker's copies are gone afterwards."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    engine = OcrmypdfEngine(packs=german_pack)
    assert engine.capabilities().available_languages == ("deu", "eng")
    src = quality.render_pdf(tmp_path / "doc.pdf", quality.GERMAN_TEXT, font="DejaVuSans", dpi=200)
    summary = BatchRunner(Settings(rotate_pages=True), engine, version="t").run([src])
    assert summary.count(Outcome.CONVERTED) == 1, summary
    result = quality.score(quality.GERMAN_TEXT, all_text(tmp_path / "doc_searchable.pdf"))
    assert result.words >= 0.98, result
    assert german_pack.read("deu")
    assert not list(scratch.glob("searchify-ocr-*"))


def test_existing_text_check_uses_the_pack(tmp_path: Path, german_pack: LanguagePackStore) -> None:
    src = synthetic.ocr_layer_pdf(tmp_path / "ocr.pdf")
    checker = OcrmypdfEngine(packs=german_pack).text_checker(("deu", "eng"))
    assert checker(src, inspect_pdf(src)).verdict is Verdict.GOOD
    german_pack.remove("deu")
    assert checker(src, inspect_pdf(src)).verdict is Verdict.UNKNOWN


def test_missing_and_damaged_languages_fail_with_their_own_reason(
    tmp_path: Path, german_pack: LanguagePackStore
) -> None:
    src = synthetic.scanned_pdf(tmp_path / "a.pdf")
    engine = OcrmypdfEngine(packs=german_pack)
    german_pack.path("deu").write_bytes(b"damaged")
    damaged = BatchRunner(Settings(), engine, version="t").run([src]).results[0]
    assert (damaged.reason, damaged.detail) == (Reason.LANGUAGE_DAMAGED, "deu")
    german_pack.remove("deu")
    missing = BatchRunner(Settings(), engine, version="t").run([src]).results[0]
    assert (missing.reason, missing.detail) == (Reason.LANGUAGE_MISSING, "deu")
    # removed after the batch was checked: the document fails with the same reason
    request = EngineRequest(src, tmp_path / "o.pdf", ("deu",), OcrMode.PRESERVE_TEXT)
    assert engine.run(request, threading.Event()).reason is Reason.LANGUAGE_MISSING
    assert not (tmp_path / "a_searchable.pdf").exists()


# -- one language per script family ---------------------------------------------------

FIGURES = language_samples.ROOT / "reports" / "language-quality"  # measured values and text


@dataclasses.dataclass(frozen=True, slots=True)
class Gate:
    characters: float
    words: float = 0.0


# Below the measured values (docs/benchmarks.md), with room for other Tesseract versions.
GATES = {
    "pol": Gate(0.95, 0.90),
    "rus": Gate(0.95, 0.90),
    "ell": Gate(0.95, 0.80),  # sometimes joins two words
    "ara": Gate(0.95, 0.90),
    "heb": Gate(0.95, 0.90),
    "hin": Gate(0.90, 0.65),  # WEAK: stray characters inside words of the text layer
    "chi_sim": Gate(0.95),
    "jpn": Gate(0.95),
    "kor": Gate(0.55),  # WEAK: page layout analysis loses a third of the text
}


def test_every_sample_has_a_gate() -> None:
    assert set(GATES) == set(language_samples.SAMPLES)


@pytest.mark.parametrize("code", sorted(language_samples.SAMPLES))
def test_script_ground_truth(tmp_path: Path, code: str) -> None:
    store = language_samples.require_pack(code)
    sample = language_samples.SAMPLES[code]
    src = language_samples.sample_pdf(tmp_path / "doc.pdf", code)
    engine = OcrmypdfEngine(packs=store)
    summary = BatchRunner(Settings(ocr_languages=(code,)), engine, version="q").run([src])
    assert summary.count(Outcome.CONVERTED) == 1, summary
    found = all_text(tmp_path / "doc_searchable.pdf")
    characters = language_samples.character_accuracy(sample.text, found)
    words = language_samples.word_accuracy(sample.text, found)
    measured = f"{sample.script}: characters {characters:.1%}, words {words:.1%}\n{found}"
    FIGURES.mkdir(parents=True, exist_ok=True)
    (FIGURES / f"{code}.txt").write_text(measured + "\n", encoding="utf-8")
    shutil.copyfile(tmp_path / "doc_searchable.pdf", FIGURES / f"{code}.pdf")
    assert characters >= GATES[code].characters, measured
    if sample.spaced:
        assert words >= GATES[code].words, measured
