# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Page language detection through the real sandboxed worker (#4, ADR 0021)."""

from pathlib import Path

import pytest
from PIL import Image

from searchify_pdf.application.workflow import BatchRunner
from searchify_pdf.domain.jobs import JobResult, Outcome
from searchify_pdf.domain.language_detection import NOT_MEASURED, UNCERTAIN
from searchify_pdf.domain.settings import ExistingTextPolicy, Settings
from searchify_pdf.engines.ocrmypdf_engine import OcrmypdfEngine
from tests import quality, synthetic
from tests.textutil import all_text

pytestmark = pytest.mark.ocr
# The French page is read with the German and English models, as before installing a pack.
FRENCH_TEXT = """Mon voisin était boulanger dans un petit village près de la mer.
Chaque matin il se levait pour aller dans la boutique avec son frère.
Il disait que le bon pain a besoin de temps et que la farine est
plus importante que le four. Nous avons encore une photo de lui."""


def convert(source: Path, settings: Settings) -> JobResult:
    summary = BatchRunner(settings, OcrmypdfEngine(), version="t").run([source])
    assert summary.count(Outcome.CONVERTED) == 1, summary
    return summary.results[0]


def test_every_page_of_a_mixed_document(tmp_path: Path) -> None:
    texts = (quality.ENGLISH_TEXT, quality.GERMAN_TEXT, FRENCH_TEXT)
    pages = [quality.render_image(text, font="DejaVuSerif", dpi=200) for text in texts]
    pages[1] = quality.degrade(pages[1], "noisy")
    pages.append(Image.new("L", pages[0].size, 255))
    source = tmp_path / "mixed.pdf"
    pages[0].save(source, "PDF", resolution=200, save_all=True, append_images=pages[1:])

    result = convert(source, Settings(detect_page_languages=True))
    installed_french = "fra" in OcrmypdfEngine().capabilities().available_languages
    assert result.languages.pages[:2] == ("eng", "deu")
    assert result.languages.pages[2] == ("fra" if installed_french else UNCERTAIN)
    assert {*result.languages.not_installed, *result.languages.not_selected} == {"fra"}
    assert result.languages.pages[3] in {UNCERTAIN, NOT_MEASURED}
    assert list(tmp_path.glob("*.txt")) == []  # recognised text stays in the private folder

    detected = all_text(tmp_path / "mixed_searchable.pdf")
    (tmp_path / "mixed_searchable.pdf").unlink()
    plain = convert(source, Settings())
    assert plain.languages.pages == ()
    assert all_text(tmp_path / "mixed_searchable.pdf") == detected  # recognition unchanged


def test_kept_pages_are_not_measured_and_replaced_ones_are(tmp_path: Path) -> None:
    source = synthetic.mixed_pdf(tmp_path / "half.pdf")
    kept = convert(source, Settings(detect_page_languages=True))
    assert kept.languages.pages == (NOT_MEASURED, UNCERTAIN)

    layer = synthetic.ocr_layer_pdf(tmp_path / "layer.pdf")
    replace = ExistingTextPolicy.ALWAYS_REPLACE
    redone = convert(layer, Settings(detect_page_languages=True, existing_text_policy=replace))
    assert len(redone.languages.pages) == 1 and redone.languages.pages[0] != NOT_MEASURED
