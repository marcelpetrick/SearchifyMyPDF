# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Ground truth and metrics for OCR in other scripts (#3, ADR 0018).

One language per script family. The pages are rendered once by
``scripts/render_language_samples.py`` and committed, so every platform recognises exactly
the same pixels whatever fonts and text shaping it has.

Metrics, both on Unicode-normalised text in **logical** (reading) order:

* **characters** — 1 minus edit distance / length, white space ignored. The main figure: it
  works for scripts without spaces, and text extracted in the wrong direction scores low.
* **words** — share of words found in order; only for scripts that separate words reliably.
"""

from __future__ import annotations

import dataclasses
import difflib
import os
import unicodedata
from pathlib import Path

import pytest
from PIL import Image

from searchify_pdf.storage.language_packs import LanguagePackStore

ROOT = Path(__file__).resolve().parent.parent
PAGE_DIR = Path(__file__).resolve().parent / "fixtures" / "languages"
PACK_HOME = ROOT / ".cache" / "language-packs"  # filled by scripts/fetch_test_languages.py
DPI = 300


@dataclasses.dataclass(frozen=True, slots=True)
class Sample:
    script: str
    text: str
    font: str  # regular face used for rendering
    spaced: bool = True  # words are separated by spaces, so counting them makes sense
    rtl: bool = False


SAMPLES = {
    "pol": Sample(
        "Latin with diacritics",
        "Umowa najmu mieszkania przy ulicy Długiej 12 zaczyna się 1 maja 2025 roku.\n"
        "Miesięczny czynsz wynosi 850 złotych i obejmuje ogrzewanie oraz wodę.\n"
        "Wypowiedzenie należy złożyć na piśmie co najmniej trzy miesiące wcześniej.",
        "NotoSans",
    ),
    "rus": Sample(
        "Cyrillic",
        "Договор аренды квартиры на Садовой улице начинается 1 мая 2025 года.\n"
        "Ежемесячная плата составляет 850 рублей и включает отопление и воду.\n"
        "Уведомление о расторжении необходимо подать письменно за три месяца.",
        "NotoSans",
    ),
    "ell": Sample(
        "Greek",
        "Η σύμβαση μίσθωσης του διαμερίσματος αρχίζει την 1 Μαΐου 2025.\n"
        "Το μηνιαίο ενοίκιο είναι 850 ευρώ και περιλαμβάνει θέρμανση και νερό.\n"
        "Η καταγγελία πρέπει να γίνει γραπτώς τρεις μήνες νωρίτερα.",
        "NotoSans",
    ),
    "ara": Sample(
        "Arabic (right to left)",
        "يبدأ عقد إيجار الشقة في أول مايو من هذا العام.\n"
        "يبلغ الإيجار الشهري 850 دينارا ويشمل التدفئة والمياه.\n"
        "يجب تقديم إشعار الإنهاء كتابيا قبل ثلاثة أشهر.",
        "NotoSansArabic",
        rtl=True,
    ),
    "heb": Sample(
        "Hebrew (right to left)",
        "חוזה השכירות של הדירה מתחיל בחודש מאי השנה.\n"
        "דמי השכירות הם 850 שקלים בחודש וכוללים חימום ומים.\n"
        "יש להודיע על סיום החוזה בכתב שלושה חודשים מראש.",
        "DejaVuSans",  # Noto Sans Hebrew has neither digits nor a full stop
        rtl=True,
    ),
    "hin": Sample(
        "Devanagari",
        "मकान का किराया समझौता पहली मई से शुरू होता है।\n"
        "मासिक किराये में पानी और बिजली का खर्च शामिल है।\n"
        "समझौता समाप्त करने की सूचना तीन महीने पहले लिखित में देनी होगी।",
        "NotoSansDevanagari",
    ),
    "chi_sim": Sample(
        "Chinese",
        "房屋租赁合同从二〇二五年五月一日开始生效。\n"
        "每月租金包括暖气费和水费，请按时付款。\n"
        "如需解除合同，应当提前三个月书面通知房东。",
        "NotoSansCJK",
        spaced=False,
    ),
    "jpn": Sample(
        "Japanese",
        "この住宅の賃貸契約は五月一日から始まります。\n"
        "毎月の家賃には暖房費と水道代が含まれています。\n"
        "解約する場合は三か月前までに書面で通知してください。",
        "NotoSansCJK",
        spaced=False,
    ),
    "kor": Sample(
        "Korean",
        "이 아파트의 임대차 계약은 오월 일일부터 시작됩니다.\n"
        "매월 임대료에는 난방비와 수도 요금이 포함됩니다.\n"
        "계약을 해지하려면 세 달 전에 서면으로 알려야 합니다.",
        "NotoSansCJK",
        spaced=False,  # OCR splits Korean words unreliably; characters are what search needs
    ),
}


def normalize(text: str) -> str:
    """Compatibility forms unified; direction marks, soft hyphens and tatweel removed."""
    folded = unicodedata.normalize("NFKC", text).casefold().replace("\u0640", "")
    return "".join(c for c in folded if unicodedata.category(c) != "Cf")


def words(text: str) -> list[str]:
    """Words without punctuation; combining marks stay part of their word."""
    cleaned = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in normalize(text))
    return cleaned.split()


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, right in enumerate(b, 1):
            substitute = previous + (left != right)
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, substitute)
    return row[-1]


def character_accuracy(truth: str, recognized: str) -> float:
    expected, found = ("".join(normalize(text).split()) for text in (truth, recognized))
    return max(0.0, 1 - edit_distance(expected, found) / len(expected))


def word_accuracy(truth: str, recognized: str) -> float:
    expected = words(truth)
    matcher = difflib.SequenceMatcher(None, expected, words(recognized), autojunk=False)
    return sum(block.size for block in matcher.get_matching_blocks()) / len(expected)


def sample_pdf(path: Path, code: str) -> Path:
    """The committed page of ``code`` as an image-only PDF."""
    with Image.open(PAGE_DIR / f"{code}.png") as page:
        page.convert("L").save(path, "PDF", resolution=DPI)
    return path


def require_pack(code: str) -> LanguagePackStore:
    """The store with the cached pack; without it skip locally, but fail in CI."""
    store = LanguagePackStore(PACK_HOME)
    if code in store.installed():
        return store
    message = f"language pack {code!r} is not cached: run scripts/fetch_test_languages.py"
    if os.environ.get("CI"):
        pytest.fail(message)
    pytest.skip(message)
