# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The measuring parts of ``scripts/compare_engines.py`` (#5)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_engines.py"


@pytest.fixture(scope="module")
def compare() -> ModuleType:
    if sys.platform == "win32":
        pytest.skip("the script needs the POSIX resource module")
    spec = importlib.util.spec_from_file_location("compare_engines", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


def test_tesseract_tsv(compare: ModuleType) -> None:
    rows = [
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
        "4\t1\t1\t1\t1\t0\t10\t20\t90\t12\t-1\t",
        "5\t1\t1\t1\t1\t1\t10\t20\t30\t12\t96.1\tfür",
        "5\t1\t1\t1\t1\t2\t50\t20\t50\t12\t95.0\tWasser",
        "5\t1\t1\t1\t2\t1\t10\t40\t30\t12\t95.0\t ",
        "5\t1\t1\t1\t2\t2\t10\t40\t30\t12\t95.0\tEnde",
    ]
    page = compare.parse_tsv("\n".join(rows))
    assert page["text"] == "für Wasser\nEnde"
    assert page["words"][:2] == [("für", (10, 20, 40, 32)), ("Wasser", (50, 20, 100, 32))]


def test_rapidocr_result_is_scaled_back(compare: ModuleType) -> None:
    quad = [[1, 2], [11, 2], [11, 6], [1, 6]]
    result = SimpleNamespace(txts=("für Wasser",), word_results=((("für", 0.9, quad),),))
    page = compare.parse_rapidocr(result, 2.0)
    assert page == {"text": "für Wasser", "words": [("für", (2.0, 4.0, 22.0, 12.0))]}
    empty = SimpleNamespace(txts=None, word_results=None)
    assert compare.parse_rapidocr(empty, 1.0) == {"text": "", "words": []}


def test_overlap(compare: ModuleType) -> None:
    box = (0, 0, 10, 10)
    assert compare.overlap(box, box) == 1.0
    assert compare.overlap(box, (5, 0, 15, 10)) == pytest.approx(1 / 3)
    assert compare.overlap(box, (10, 0, 20, 10)) == compare.overlap(box, (0, 11, 10, 20)) == 0.0
    found = [("a", (5, 0, 15, 10)), ("a", box)]
    assert compare.box_overlaps((("a", box), ("b", box)), found) == ([1.0], 1)


def test_scores_expose_a_lost_umlaut_and_sharp_s(compare: ModuleType) -> None:
    def score(text: str) -> dict[str, float]:
        sample = compare.Sample("de", "x", Path("x.png"), truth="Größe für alle")
        page = {"text": text, "words": [], "cpu": 1.0, "wall": 2.0}
        result: dict[str, float] = compare.score_group([sample], [page])
        return result

    assert score("Größe für alle")["umlaut_words_exact"] == 1.0
    damaged = score("Grösse für alle")
    assert damaged["umlaut_words_exact"] == 0.5
    assert score("Groesse fur alle")["words_mean"] == pytest.approx(1 / 3, abs=1e-4)
