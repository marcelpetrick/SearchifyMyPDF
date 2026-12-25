#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Compare OCR engines on the project's ground truth: accuracy, word boxes, speed, memory (#5).

Usage::

    scripts/compare_engines.py [--rapidocr-python /path/to/venv/bin/python]
                               [--out reports/engine-comparison.json]

Tesseract is always measured (languages ``deu+eng`` and one thread, like the application).
RapidOCR is measured when the Python of an environment with ``rapidocr`` and ``onnxruntime``
is given; it is no dependency of this project. Each engine reads the same page images in its
own process (``--recognize``), configured like OCRmyPDF's adapter: bundled PP-OCRv6 small
models, one thread, pages shrunk to 2000 pixels. That process refuses every network
connection, so a model download ends in an error instead of going unnoticed.

The images go straight to the engines: no deskew and no PDF step, unlike
``tests/integration/test_ocr_quality.py``. Compare CPU seconds on a busy machine, not wall time.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import platform
import resource
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

ROOT = Path(__file__).resolve().parent.parent
MAX_SIDE = 2000  # OCRmyPDF's default for RapidOCR
REAL_DPI = 300
Box = tuple[float, float, float, float]  # left, top, right, bottom in pixels


# -- engine processes (standard library and the engine only) -------------------------------


def _refuse_network(*_args: object, **_kwargs: object) -> NoReturn:
    raise OSError("network access refused: the comparison runs offline")


def _page(lines: list[str], words: list[tuple[str, Box]]) -> dict[str, Any]:
    return {"text": "\n".join(lines), "words": words}


def parse_tsv(tsv: str) -> dict[str, Any]:
    """Text and word boxes from Tesseract's TSV output."""
    lines: dict[tuple[str, ...], list[str]] = {}
    words: list[tuple[str, Box]] = []
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) != 12 or cells[0] != "5" or not cells[11].strip():
            continue
        left, top, width, height = (float(cell) for cell in cells[6:10])
        lines.setdefault(tuple(cells[1:5]), []).append(cells[11])
        words.append((cells[11], (left, top, left + width, top + height)))
    return _page([" ".join(line) for line in lines.values()], words)


def _tesseract() -> tuple[str, Callable[[str], dict[str, Any]]]:
    exe = shutil.which("tesseract")
    if exe is None:
        raise SystemExit("tesseract not found")
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}

    def run(*args: str) -> str:
        done = subprocess.run(
            [exe, *args], capture_output=True, text=True, encoding="utf-8", check=True, env=env
        )
        return done.stdout

    version = run("--version").splitlines()[0]
    return version, lambda image: parse_tsv(run(image, "stdout", "-l", "deu+eng", "tsv"))


def parse_rapidocr(result: Any, scale: float) -> dict[str, Any]:
    """Text and word boxes from a RapidOCR result on an image shrunk by ``scale``."""
    words: list[tuple[str, Box]] = []
    for line in result.word_results or ():
        for text, _score, quad in line:
            xs = [float(point[0]) * scale for point in quad]
            ys = [float(point[1]) * scale for point in quad]
            words.append((str(text), (min(xs), min(ys), max(xs), max(ys))))
    return _page([str(text) for text in result.txts or ()], words)


def _rapidocr() -> tuple[str, Callable[[str], dict[str, Any]]]:
    from importlib.metadata import version

    import rapidocr  # type: ignore[import-not-found,unused-ignore]
    from PIL import Image

    engine = rapidocr.RapidOCR(
        params={
            "Global.log_level": "error",
            "Global.max_side_len": MAX_SIDE,
            "Global.return_word_box": True,
            "Global.use_cls": False,
            "Det.max_candidates": 100_000,
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            "Rec.ocr_version": rapidocr.OCRVersion("PP-OCRv6"),
            "Rec.model_type": rapidocr.ModelType("small"),
            "Rec.lang_type": rapidocr.LangRec("ch"),
        }
    )

    def recognize(path: str) -> dict[str, Any]:
        with Image.open(path) as source:
            image = source.convert("L")
        scale = max(1.0, max(image.size) / MAX_SIDE)
        if scale > 1.0:
            size = (round(image.width / scale), round(image.height / scale))
            image = image.resize(size, Image.Resampling.LANCZOS)
        return parse_rapidocr(engine(image), scale)

    name = f"rapidocr {version('rapidocr')} / onnxruntime {version('onnxruntime')}"
    return name, recognize


ENGINES = {"tesseract": _tesseract, "rapidocr": _rapidocr}


def _cpu_seconds() -> float:
    usage = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return sum(u.ru_utime + u.ru_stime for u in usage)


def recognize(engine: str, images: list[str]) -> dict[str, Any]:
    """Runs in the engine's own process: every image with timings, and the peak memory."""
    socket.socket.connect = _refuse_network  # type: ignore[method-assign,assignment]
    socket.getaddrinfo = _refuse_network
    start = time.monotonic()
    version, read = ENGINES[engine]()
    load = time.monotonic() - start
    pages = []
    for image in images:
        wall, cpu = time.monotonic(), _cpu_seconds()
        page = read(image)
        page["wall"], page["cpu"] = time.monotonic() - wall, _cpu_seconds() - cpu
        pages.append(page)
    # Tesseract is a child process, RapidOCR a library in this one.
    who = resource.RUSAGE_CHILDREN if engine == "tesseract" else resource.RUSAGE_SELF
    peak = resource.getrusage(who).ru_maxrss / (2**20 if sys.platform == "darwin" else 2**10)
    return {"version": version, "load_seconds": load, "peak_rss_mib": peak, "pages": pages}


# -- pages and scores ----------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Sample:
    group: str
    name: str
    image: Path
    truth: str = ""  # full ground truth, or
    keywords: tuple[str, ...] = ()  # words that must be found
    boxes: tuple[tuple[str, Box], ...] = ()


def true_boxes(text: str, *, font: str, dpi: int) -> list[tuple[str, Box]]:
    """Where ``tests.quality.render_image`` draws each word."""
    from PIL import Image, ImageDraw, ImageFont
    from tests import quality

    size = dpi // 6
    face = ImageFont.truetype(str(quality.FONT_DIR / f"{font}.ttf"), size)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    found: list[tuple[str, Box]] = []
    y = dpi
    for line in text.splitlines():
        done = ""
        for word in line.split():
            x = int(dpi * 0.8) + draw.textlength(done, font=face)
            found.append((word, draw.textbbox((x, y), word, font=face)))
            done += f"{word} "
        y += int(size * 1.6)
    return found


def build_samples(folder: Path) -> list[Sample]:
    import pypdfium2
    from tests import quality, realcorpus

    samples = []

    def add(group: str, name: str, image: Any, dpi: int, **truth: Any) -> None:
        path = folder / f"{len(samples):02d}.png"
        image.save(path, dpi=(dpi, dpi))
        samples.append(Sample(group, name, path, **truth))

    for language, text in sorted(quality.TEXTS.items()):
        for font in quality.FONTS:
            for dpi in quality.DPIS:
                page = quality.render_image(text, font=font, dpi=dpi)
                boxes = tuple(true_boxes(text, font=font, dpi=dpi))
                add(f"{language} clean", f"{font} {dpi}", page, dpi, truth=text, boxes=boxes)
        page = quality.render_image(text, font="DejaVuSerif", dpi=200)
        for variant in quality.DEGRADATIONS:
            degraded = quality.degrade(page, variant)
            add(f"{language} defects", variant, degraded, 200, truth=text)

    def pages(path: Path) -> list[Any]:
        document = pypdfium2.PdfDocument(str(path))
        try:
            return [
                document[i].render(scale=REAL_DPI / 72).to_pil().convert("L")
                for i in range(len(document))
            ]
        finally:
            document.close()

    bgbl = pages(quality.BGBL_IMAGE_ONLY)[0]
    add("de real 1950", "bgbl", bgbl, REAL_DPI, truth=quality.bgbl_truth())
    for document in realcorpus.documents():
        if document.path in (quality.BGBL_IMAGE_ONLY, quality.BGBL_TEXT_LAYER):
            continue
        # The keywords of a document are spread over its pages: score its first page
        # only when it is the only one.
        images = pages(document.path)
        if len(images) == 1:
            add("en real", document.file, images[0], REAL_DPI, keywords=document.words)
    return samples


def overlap(a: Box, b: Box) -> float:
    """Intersection over union."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    both = width * height
    areas = sum((box[2] - box[0]) * (box[3] - box[1]) for box in (a, b))
    return both / (areas - both)


def box_overlaps(
    truth: tuple[tuple[str, Box], ...], found: list[tuple[str, Box]]
) -> tuple[list[float], int]:
    """Overlap of each true word with its best box of the same text, and how many had none."""
    overlaps, missing = [], 0
    for word, box in truth:
        same = [overlap(box, tuple(other)) for text, other in found if text == word]
        if same:
            overlaps.append(max(same))
        else:
            missing += 1
    return overlaps, missing


def score_group(samples: list[Sample], pages: list[dict[str, Any]]) -> dict[str, Any]:
    from tests import quality

    words, chars, special, keywords, overlaps = [], [], [], [], []
    without_box = 0
    for sample, page in zip(samples, pages, strict=True):
        if sample.keywords:
            keywords += [k.casefold() in page["text"].casefold() for k in sample.keywords]
            continue
        result = quality.score(sample.truth, page["text"])
        words.append(result.words)
        chars.append(result.chars)
        # Not quality.words(): its case folding turns ß into ss and would hide a lost ß.
        read = set(page["text"].replace("\n", " ").split())
        special += [w in read for w in sample.truth.split() if set(w.lower()) & set("äöüß")]
        found, missing = box_overlaps(sample.boxes, page["words"])
        overlaps += found
        without_box += missing

    def mean(values: list[Any]) -> float | None:
        return round(statistics.mean(values), 4) if values else None

    return {
        "pages": len(samples),
        "words_mean": mean(words),
        "words_min": round(min(words), 4) if words else None,
        "chars_mean": mean(chars),
        "umlaut_words_exact": mean(special),
        "keywords": mean(keywords),
        "box_iou_mean": mean(overlaps),
        "words_without_exact_box": without_box if overlaps else None,
        "cpu_seconds_median": round(statistics.median(p["cpu"] for p in pages), 2),
        "wall_seconds_median": round(statistics.median(p["wall"] for p in pages), 2),
    }


def measure(engine: str, python: str, samples: list[Sample]) -> dict[str, Any]:
    done = subprocess.run(
        [python, "-I", str(Path(__file__).resolve()), "--recognize", engine],
        input=json.dumps([str(sample.image) for sample in samples]),
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        check=True,
    )
    raw = json.loads(done.stdout)
    groups = {}
    for group in dict.fromkeys(sample.group for sample in samples):
        chosen = [i for i, sample in enumerate(samples) if sample.group == group]
        groups[group] = score_group([samples[i] for i in chosen], [raw["pages"][i] for i in chosen])
    return {
        "version": raw["version"],
        "load_seconds": round(raw["load_seconds"], 2),
        "peak_rss_mib": round(raw["peak_rss_mib"]),
        "groups": groups,
    }


def table(engines: dict[str, Any]) -> str:
    def percent(value: float | None) -> str:
        return "—" if value is None else f"{value:.1%}"

    rows = [
        "| Engine | Pages | Words (mean / worst) | Characters | Exact umlaut/ß words"
        " | Keywords | Word box overlap | CPU s per page |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, engine in engines.items():
        for group, g in engine["groups"].items():
            rows.append(
                f"| {name} | {group} ({g['pages']}) | {percent(g['words_mean'])} / "
                f"{percent(g['words_min'])} | {percent(g['chars_mean'])} | "
                f"{percent(g['umlaut_words_exact'])} | {percent(g['keywords'])} | "
                f"{percent(g['box_iou_mean'])} | {g['cpu_seconds_median']} |"
            )
    return "\n".join(rows)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--rapidocr-python", help="Python of an environment with RapidOCR")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "engine-comparison.json")
    parser.add_argument("--recognize", choices=sorted(ENGINES), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.recognize:
        json.dump(recognize(args.recognize, json.load(sys.stdin)), sys.stdout)
        return 0
    sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
    os.environ.setdefault("TESSDATA_PREFIX", str(ROOT / ".cache" / "tessdata"))
    pythons = {"tesseract": sys.executable}
    if args.rapidocr_python:
        pythons["rapidocr"] = args.rapidocr_python
    with tempfile.TemporaryDirectory() as folder:
        samples = build_samples(Path(folder))
        engines = {name: measure(name, python, samples) for name, python in pythons.items()}
    report = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "load_average": os.getloadavg(),
        "engines": engines,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(table(engines))
    for name, engine in engines.items():
        print(f"{name}: {engine['version']}, peak {engine['peak_rss_mib']} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
