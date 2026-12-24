#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Render the ground-truth pages of ``tests/language_samples.py`` for other scripts.

Usage::

    scripts/render_language_samples.py [--fonts /usr/share/fonts]

Writes ``tests/fixtures/languages/<code>.png``. Needs the Noto fonts (SIL Open Font
License 1.1), DejaVu Sans for Hebrew, and a Pillow with Raqm/FriBiDi, because Arabic and Devanagari need text
shaping. Only needed when a text changes: the pages are committed so that tests don't
depend on installed fonts.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tests.language_samples import DPI, PAGE_DIR, SAMPLES, Sample  # noqa: E402

CJK_FACES = {"jpn": 0, "kor": 1, "chi_sim": 2}  # face numbers in NotoSansCJK-Regular.ttc
LOCALES = {"ara": "ar", "heb": "he", "hin": "hi"}


def load_font(fonts: Path, code: str, sample: Sample) -> ImageFont.FreeTypeFont:
    suffix = "ttc" if code in CJK_FACES else "ttf"
    names = {sample.font, f"{sample.font}-Regular"}
    path = next(p for p in sorted(fonts.rglob(f"{sample.font}*.{suffix}")) if p.stem in names)
    face = ImageFont.truetype(
        str(path), DPI // 6, index=CJK_FACES.get(code, 0), layout_engine=ImageFont.Layout.RAQM
    )
    box = bytes(face.getmask("\uffff"))  # what the font draws for a character it lacks
    lacking = {c for c in sample.text if not c.isspace() and bytes(face.getmask(c)) == box}
    if lacking:
        raise SystemExit(f"{code}: {path.name} has no glyph for {sorted(lacking)}")
    print(f"{code}: {path.name} {face.getname()}")
    return face


def render(code: str, sample: Sample, font: ImageFont.FreeTypeFont) -> Image.Image:
    width, height = int(8.27 * DPI), int(11.69 * DPI)
    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    margin = int(DPI * 0.8)
    for number, line in enumerate(sample.text.splitlines()):
        draw.text(
            (width - margin if sample.rtl else margin, DPI + number * DPI // 3),
            line,
            fill=0,
            font=font,
            anchor="ra" if sample.rtl else "la",
            direction="rtl" if sample.rtl else "ltr",
            language=LOCALES.get(code),
        )
    return page.quantize(16)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the OCR test pages for other scripts.")
    parser.add_argument("--fonts", type=Path, default=Path("/usr/share/fonts"))
    args = parser.parse_args()
    if not (features.check("raqm") and features.check("fribidi")):
        print("Pillow lacks Raqm or FriBiDi; the text would be drawn wrongly", file=sys.stderr)
        return 1
    PAGE_DIR.mkdir(parents=True, exist_ok=True)
    for code, sample in SAMPLES.items():
        page = render(code, sample, load_font(args.fonts, code, sample))
        page.save(PAGE_DIR / f"{code}.png", optimize=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
