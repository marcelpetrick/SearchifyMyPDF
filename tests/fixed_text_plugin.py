# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""OCRmyPDF plugin of the test-only engine: "recognizes" the same line on every page."""

from __future__ import annotations

from collections.abc import Set
from pathlib import Path
from typing import Any

from ocrmypdf import hookimpl
from ocrmypdf.hocrtransform import BoundingBox, OcrClass, OcrElement
from ocrmypdf.pluginspec import OcrEngine, OrientationConfidence
from PIL import Image

ENGINE_NAME = "fixed-text"
WORDS = ("Prüfgröße", "zweite", "Engine")


class FixedTextRecognizer(OcrEngine):
    @staticmethod
    def version() -> str:
        return "1"

    @staticmethod
    def creator_tag(options: Any) -> str:
        return "fixed-text 1"

    def __str__(self) -> str:
        return "fixed-text 1"

    @staticmethod
    def languages(options: Any) -> Set[str]:
        return {"deu", "eng"}

    @staticmethod
    def get_orientation(input_file: Path, options: Any) -> OrientationConfidence:
        return OrientationConfidence(angle=0, confidence=0.0)

    @staticmethod
    def supports_generate_ocr() -> bool:
        return True

    @staticmethod
    def generate_ocr(
        input_file: Path, options: Any, page_number: int = 0
    ) -> tuple[OcrElement, str]:
        with Image.open(input_file) as image:
            width, height = image.size
            dpi = float(image.info["dpi"][0])
        top, bottom, step = height // 10, height // 10 + height // 40, width // 5
        words = [
            OcrElement(
                ocr_class=OcrClass.WORD,
                bbox=BoundingBox(
                    left=step * (i + 1), top=top, right=step * (i + 2) - 20, bottom=bottom
                ),
                text=word,
            )
            for i, word in enumerate(WORDS)
        ]
        line_box = BoundingBox(left=step, top=top, right=step * 4 - 20, bottom=bottom)
        line = OcrElement(ocr_class=OcrClass.LINE, bbox=line_box, children=words)
        paragraph = OcrElement(ocr_class=OcrClass.PARAGRAPH, bbox=line_box, children=[line])
        page = OcrElement(
            ocr_class=OcrClass.PAGE,
            bbox=BoundingBox(left=0, top=0, right=width, bottom=height),
            children=[paragraph],
            dpi=dpi,
            page_number=page_number,
        )
        return page, " ".join(WORDS)

    @staticmethod
    def generate_hocr(input_file: Path, output_hocr: Path, output_text: Path, options: Any) -> None:
        raise NotImplementedError

    @staticmethod
    def generate_pdf(input_file: Path, output_pdf: Path, output_text: Path, options: Any) -> None:
        raise NotImplementedError


@hookimpl
def get_ocr_engine(options: Any) -> OcrEngine | None:
    selected = getattr(options, "ocr_engine", "auto") == ENGINE_NAME
    return FixedTextRecognizer() if selected else None
