# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""The README badges show measured values, never rounded up."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "badge_data.py"


@pytest.fixture(scope="module")
def badges() -> ModuleType:
    spec = importlib.util.spec_from_file_location("badge_data", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_measured_values_become_badges(badges: ModuleType, tmp_path: Path) -> None:
    totals = {
        "covered_lines": 9999,
        "num_statements": 10001,
        "covered_branches": 989,
        "num_branches": 1000,
    }
    coverage, mutation = tmp_path / "coverage.json", tmp_path / "mutation.json"
    coverage.write_text(json.dumps({"totals": totals}))
    mutation.write_text(json.dumps({"killed": 1105, "total": 1105}))
    out = tmp_path / "out"
    assert badges.main([str(out), "--coverage", str(coverage), "--mutation", str(mutation)]) == 0
    shown = {path.name: json.loads(path.read_text()) for path in out.iterdir()}
    assert shown["line-coverage.json"]["message"] == "99.98%"
    assert shown["line-coverage.json"]["color"] == "brightgreen"
    assert shown["branch-coverage.json"]["message"] == "98.9%"
    assert shown["branch-coverage.json"]["color"] == "red"  # below its 99 % gate
    assert shown["mutation-score.json"]["message"] == "100%"


@pytest.mark.parametrize(("part", "whole"), [(0, 0), (2, 1), (-1, 5)])
def test_impossible_numbers_are_refused(badges: ModuleType, part: int, whole: int) -> None:
    with pytest.raises(ValueError, match="not a measurement"):
        badges.badge("x", part, whole, 99)


def test_nothing_measured_is_an_error(badges: ModuleType, tmp_path: Path) -> None:
    assert badges.main([str(tmp_path)]) == 2
