# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""One private language folder per run for Tesseract (ADR 0018).

Tesseract reads all models of a run from a single folder. When a configured language is
an installed pack, the models this run needs are *copied* into the worker's temporary
folder, the only place the sandbox lets it write to. So the sandbox needs no additional
read grant, and a compromised worker can change nothing but its own copy. (A hard link
would be the installed pack itself, writable from inside the sandbox.)
"""

from __future__ import annotations

import dataclasses
import shutil
from collections.abc import Sequence
from pathlib import Path

from searchify_pdf.domain.languages import PackError
from searchify_pdf.engines.base import LanguagePacks

FOLDER = "tessdata"
ORIENTATION = "osd"


@dataclasses.dataclass(frozen=True, slots=True)
class BaseData:
    """What Tesseract offers without any installed pack: the bundle or the system."""

    folder: Path | None
    languages: tuple[str, ...]


def build_folder(
    parent: Path,
    languages: Sequence[str],
    base: BaseData,
    packs: LanguagePacks,
    *,
    orientation: bool = False,
) -> Path | None:
    """The folder with exactly ``languages``, or None when the base data has them all.

    ``orientation`` adds the model that "fix rotated pages" needs, if there is one.
    Raises :class:`PackError` for a missing or damaged pack and :class:`OSError` when the
    copy fails.
    """
    if all(code in base.languages for code in languages):
        return None
    if base.folder is None:
        raise PackError("not_installed", "tessdata")
    target = parent / FOLDER
    target.mkdir()
    for code in languages:
        if code in base.languages:
            shutil.copyfile(_model(base.folder, code), _model(target, code))
        else:
            _model(target, code).write_bytes(packs.read(code))
    if orientation and _model(base.folder, ORIENTATION).is_file():
        shutil.copyfile(_model(base.folder, ORIENTATION), _model(target, ORIENTATION))
    configs = base.folder / "configs"  # OCRmyPDF asks for the "hocr" and "txt" outputs
    if configs.is_dir():
        shutil.copytree(configs, target / "configs", copy_function=shutil.copyfile)
        # copytree takes over the mode: a read-only folder could not be removed again
        (target / "configs").chmod(0o700)
    return target


def _model(folder: Path, code: str) -> Path:
    return folder / f"{code}.traineddata"
