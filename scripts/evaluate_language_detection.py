#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Measure page language detection on synthetic and real pages (#4, ADR 0021).

Usage::

    scripts/evaluate_language_detection.py --packs FOLDER [--osd .cache/tessdata]
        [--jobs 8] [--out reports/language-detection.json]

``--packs`` holds ``<code>.traineddata`` files of tessdata_fast 4.1.0. Every page is
recognised by the ``tesseract`` command and judged by

* ``words``    — the function words of :mod:`searchify_pdf.domain.language_detection`,
* ``trigrams`` — letter trigrams of the word lists inside the language packs
  (needs ``combine_tessdata`` and ``dawg2wordlist``),
* ``confidence`` — one recognition per candidate language, highest mean confidence,
* ``script``   — Tesseract's orientation and script detection (OSD).

It also compares the recognition quality of the configured languages with the detected
language put first or used alone. Figures of the held-out texts only; the thresholds were
chosen on other texts. Times are ratios to the recognition of the same page.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

import pypdfium2
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from tests import detection_texts, language_samples, quality, realcorpus  # noqa: E402

from searchify_pdf.domain.language_detection import UNCERTAIN, detect_language  # noqa: E402

CANDIDATES = ("eng", "deu", "fra", "ita", "spa", "por", "nld", "pol")
MIXED = ("deu", "eng", "fra", "pol")  # a configured set for documents in four languages
CYRILLIC = ("rus", "ukr", "bul", "srp")
ENV = {**os.environ, "OMP_THREAD_LIMIT": "1"}


def page(text: str, font: str = "DejaVuSerif") -> Image.Image:
    lines = [part for line in text.splitlines() for part in textwrap.wrap(line, 72)]
    return quality.render_image("\n".join(lines), font=font, dpi=200)


def tesseract(image: Path, tessdata: Path, *args: str) -> tuple[str, float]:
    command = ["tesseract", str(image), "stdout", "--tessdata-dir", str(tessdata), *args]
    start = time.perf_counter()
    done = subprocess.run(command, capture_output=True, text=True, env=ENV, check=False)
    return done.stdout, time.perf_counter() - start


def mean_confidence(tsv: str) -> float:
    rows = [line.split("\t") for line in tsv.splitlines()[1:]]
    values = [float(row[10]) for row in rows if len(row) == 12 and row[11].strip()]
    return statistics.fmean(values) if values else 0.0


def trigrams(words: list[str]) -> collections.Counter[str]:
    counts: collections.Counter[str] = collections.Counter()
    for word in words:
        padded = f" {word.casefold()} "
        counts.update(padded[i : i + 3] for i in range(len(padded) - 2))
    return counts


def trigram_profiles(packs: Path) -> dict[str, collections.Counter[str]]:
    """The 3000 most frequent trigrams of each pack's own word list."""
    if shutil.which("dawg2wordlist") is None or shutil.which("combine_tessdata") is None:
        return {}
    profiles = {}
    with tempfile.TemporaryDirectory() as name:
        for pack in sorted(packs.glob("*.traineddata")):
            prefix = f"{name}/{pack.stem}."
            subprocess.run(["combine_tessdata", "-u", str(pack), prefix], capture_output=True)
            files = [f"{prefix}{part}" for part in ("lstm-unicharset", "lstm-word-dawg", "txt")]
            subprocess.run(["dawg2wordlist", *files], capture_output=True)
            if Path(files[2]).is_file():
                words = Path(files[2]).read_text(encoding="utf-8").split()
                profiles[pack.stem] = collections.Counter(dict(trigrams(words).most_common(3000)))
    return profiles


def cosine(a: collections.Counter[str], b: collections.Counter[str]) -> float:
    norm = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return sum(v * b[k] for k, v in a.items()) / norm if norm else 0.0


def by_trigrams(text: str, profiles: dict[str, collections.Counter[str]]) -> str:
    tokens = [word for word in text.split() if any(c.isalpha() for c in word)]
    if len(tokens) < 12:
        return UNCERTAIN
    mine = trigrams(tokens)
    ranked = sorted(((cosine(mine, p), code) for code, p in profiles.items()), reverse=True)
    return ranked[0][1] if ranked[0][0] >= 1.1 * ranked[1][0] else UNCERTAIN


def cases() -> list[tuple[str, str, str, Image.Image]]:
    """(group, expected answer, languages used for the recognition, page)"""
    found = []
    for code, text in detection_texts.HELD_OUT.items():
        image = page(text)
        found.append(("right model", code, code, image))
        if code not in ("eng", "deu"):
            group = "deu+eng, other script" if code in (*CYRILLIC, "ell") else "deu+eng, Latin"
            found.append((group, code, "deu+eng", image))
        if code in CANDIDATES:
            used = "deu+fra+pol+eng" if code in MIXED else code
            for variant in quality.DEGRADATIONS:
                found.append((f"defect: {variant}", code, used, quality.degrade(image, variant)))
            for angle in (90, 180):
                turned = image.rotate(angle, expand=True)
                found.append((f"rotated {angle}", code, used, turned))
            short = page(" ".join(text.split()[:8]))
            found.append(("short (8 words)", code, used, short))
        if code in MIXED:
            found.append(("mixed document", code, "deu+fra+pol+eng", page(text, "DejaVuSans")))
    for code in language_samples.SAMPLES:
        with Image.open(language_samples.PAGE_DIR / f"{code}.png") as sample:
            found.append(("script samples", code, code, sample.convert("L")))
    for name, text in detection_texts.UNSUPPORTED.items():
        found.append((f"no profile: {name}", UNCERTAIN, "deu+eng", page(text)))
    for code, text in detection_texts.SPARSE.items():
        found.append(("sparse (invoice)", code, "deu+eng", page(text)))
    blank = Image.new("L", (1654, 2338), 255)
    found.append(("blank", UNCERTAIN, "deu+eng", blank))
    found.append(("blank, noisy", UNCERTAIN, "deu+eng", quality.degrade(blank, "noisy")))
    german, english = (detection_texts.HELD_OUT[code] for code in ("deu", "eng"))
    found.append(("two languages on a page", UNCERTAIN, "deu+eng", page(f"{german}\n{english}")))
    for entry in realcorpus.documents():
        document = pypdfium2.PdfDocument(str(entry.path))
        for number in range(len(document)):
            image = document[number].render(scale=200 / 72, grayscale=True).to_pil()
            expected = "deu" if entry.file.startswith("bgbl") else "eng"
            found.append(("real scans", expected, "deu+eng", image.convert("L")))
        document.close()
    return found


def verdict(expected: str, answer: str) -> str:
    if answer == expected:
        return "right"
    return "abstained" if answer == UNCERTAIN else "wrong"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--packs", type=Path, required=True)
    parser.add_argument("--osd", type=Path, default=ROOT / ".cache" / "tessdata")
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "language-detection.json")
    args = parser.parse_args()
    profiles = trigram_profiles(args.packs)

    def judge(item: tuple[int, tuple[str, str, str, Image.Image]]) -> dict[str, object]:
        number, (group, expected, languages, image) = item
        path = folder / f"{number}.png"
        image.save(path, dpi=(200, 200))
        text, seconds = tesseract(path, args.packs, "-l", languages)
        start = time.perf_counter()
        answers = {"words": detect_language(text)}
        spent = time.perf_counter() - start
        if profiles:
            answers["trigrams"] = by_trigrams(text, profiles)
        osd, osd_seconds = tesseract(path, args.osd, "--psm", "0", "-l", "osd")
        fields = dict(line.split(": ", 1) for line in osd.splitlines() if ": " in line)
        row: dict[str, object] = {
            "group": group,
            "expected": expected,
            "languages": languages,
            "script": fields.get("Script", ""),
            "script_confidence": float(fields.get("Script confidence", 0)),
            "detect_ratio": spent / seconds,
            "osd_ratio": osd_seconds / seconds,
        }
        if group == "right model" and expected in CANDIDATES:
            scores = {}
            total = 0.0
            for code in CANDIDATES:
                tsv = ("-c", "tessedit_create_tsv=1")
                output, took = tesseract(path, args.packs, "-l", code, *tsv)
                scores[code] = mean_confidence(output)
                total += took
            answers["confidence"] = max(scores, key=lambda code: scores[code])
            row["confidence_ratio"] = total / seconds
            row["confidences"] = scores
        if languages == "deu+fra+pol+eng" and expected in MIXED and "rotated" not in group:
            truth = detection_texts.HELD_OUT[expected]
            truth = " ".join(truth.split()[:8]) if group.startswith("short") else truth
            others = [code for code in languages.split("+") if code != expected]
            row["quality"] = {
                name: quality.score(truth, tesseract(path, args.packs, "-l", used)[0]).words
                for name, used in (
                    ("configured", languages),
                    ("detected first", "+".join([expected, *others])),
                    ("detected only", expected),
                )
            }
        row["answers"] = answers
        return row

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(judge, enumerate(cases())))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")

    for method in ("words", "trigrams", "confidence"):
        print(
            f"\n## {method}\n\n| Pages | Count | Right | Abstained | Wrong |\n| --- "
            + "| --- " * 4
            + "|"
        )
        groups: dict[str, collections.Counter[str]] = {}
        errors = []
        for row in rows:
            answers = row["answers"]
            assert isinstance(answers, dict)
            if method in answers:
                result = verdict(str(row["expected"]), answers[method])
                groups.setdefault(str(row["group"]), collections.Counter())[result] += 1
                if result == "wrong":
                    errors.append(f"{row['group']}: {row['expected']} → {answers[method]}")
        for group, counts in groups.items():
            print(
                f"| {group} | {counts.total()} | {counts['right']} | {counts['abstained']} | {counts['wrong']} |"
            )
        total = sum(groups.values(), collections.Counter())
        print(
            f"| **all** | {total.total()} | {total['right']} | {total['abstained']} | {total['wrong']} |"
        )
        print("wrong:", errors)
    for key in ("detect_ratio", "osd_ratio", "confidence_ratio"):
        print(
            key, f"median {statistics.median([float(str(r[key])) for r in rows if key in r]):.4f}"
        )
    print(
        "\nscripts:",
        [(r["group"], r["expected"], r["script"], r["script_confidence"]) for r in rows],
    )
    scores = [row["quality"] for row in rows if "quality" in row]
    for name in ("configured", "detected first", "detected only"):
        values = [score[name] for score in scores if isinstance(score, dict)]
        print(
            f"{name}: mean words {statistics.fmean(values):.4f}, lowest {min(values):.4f}, pages {len(values)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
