#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Turn measured results into the data files behind the README badges.

Usage::

    scripts/badge_data.py OUT_DIR [--coverage coverage.json] [--mutation mutation-score.json]

Writes one shields.io endpoint file per value: ``line-coverage.json`` and
``branch-coverage.json`` from coverage.py's report, ``mutation-score.json`` from
``mutation_score.py --json``. CI publishes them with ``scripts/publish_badges.sh``.
Values are rounded down, so a badge never shows more than was measured.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def badge(label: str, part: int, whole: int, minimum: int) -> dict[str, object]:
    """One shields.io endpoint; green from ``minimum`` percent on."""
    if not 0 <= part <= whole or whole == 0:
        raise ValueError(f"{label}: {part} of {whole} is not a measurement")
    hundredths = part * 10000 // whole
    whole_percent, rest = divmod(hundredths, 100)
    text = f"{whole_percent}.{rest:02d}".rstrip("0").rstrip(".")
    color = "brightgreen" if hundredths >= minimum * 100 else "red"
    return {"schemaVersion": 1, "label": label, "message": f"{text}%", "color": color}


def coverage_badges(report: Path) -> dict[str, dict[str, object]]:
    totals = json.loads(report.read_text(encoding="utf-8"))["totals"]
    lines = badge("line coverage", totals["covered_lines"], totals["num_statements"], 99)
    branches = badge("branch coverage", totals["covered_branches"], totals["num_branches"], 99)
    return {"line-coverage.json": lines, "branch-coverage.json": branches}


def mutation_badges(report: Path) -> dict[str, dict[str, object]]:
    counts = json.loads(report.read_text(encoding="utf-8"))
    return {"mutation-score.json": badge("mutation score", counts["killed"], counts["total"], 95)}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Write the data files of the README badges.")
    parser.add_argument("out", type=Path)
    parser.add_argument("--coverage", type=Path)
    parser.add_argument("--mutation", type=Path)
    args = parser.parse_args(argv)
    badges: dict[str, dict[str, object]] = {}
    if args.coverage:
        badges |= coverage_badges(args.coverage)
    if args.mutation:
        badges |= mutation_badges(args.mutation)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, content in badges.items():
        (args.out / name).write_text(json.dumps(content) + "\n", encoding="utf-8")
        print(f"{name}: {content['message']}")
    return 0 if badges else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
