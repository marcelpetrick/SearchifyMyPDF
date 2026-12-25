# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""In which language is the recognised text of a page? (#4, ADR 0021)

Every page is judged on its own, never a document from its first page. The evidence is the
frequent function words of a language (:mod:`searchify_pdf.domain.language_words`), or the
script itself for Chinese, Japanese and Korean. Too little evidence, or two languages that
explain the page almost equally well, give ``uncertain``: a normal result, not an error.

A page is compared with *all* known languages, also with ones that are not installed.
Otherwise a French page would look like the least bad installed language. A language that
is not installed is never reported as detected, only as a hint (:class:`LanguageReport`).
"""

from __future__ import annotations

import collections
import dataclasses
import functools
import unicodedata
from collections.abc import Collection, Iterable, Sequence

from searchify_pdf.domain.language_words import FUNCTION_WORDS

UNCERTAIN = "uncertain"
NOT_MEASURED = "not_measured"  # no freshly recognised text: kept, failed or not requested

# Chosen on tests/detection_development.py, measured on the held-out texts
# (docs/benchmarks.md "Page language detection").
MIN_WORDS = 12
MIN_SHARE = 0.20  # of the words must be function words of the language
MIN_LEAD = 3  # words that speak for the language and not for another one …
LEAD_RATIO = 3  # … and that many times the words that speak only for the other one
MIN_CHARACTERS = 20  # for scripts written without spaces between words

# Frequent characters that only one of the two Chinese writing standards uses.
_SIMPLIFIED = frozenset("们这为国来时会说对开过还发样经现于学个后应关书长门问间实点无从业东车")
_TRADITIONAL = frozenset("們這為國來時會說對開過還發樣經現於學個後應關書長門問間實點無從業東車")

KNOWN_LANGUAGES = frozenset({*FUNCTION_WORDS, "jpn", "kor", "chi_sim", "chi_tra"})
PAGE_VALUES = KNOWN_LANGUAGES | {UNCERTAIN, NOT_MEASURED}


@functools.cache
def _known_words() -> dict[str, frozenset[str]]:
    return {code: frozenset(text.casefold().split()) for code, text in FUNCTION_WORDS.items()}


def _tokens(text: str) -> list[str]:
    """Runs of letters with their combining marks, case-folded."""
    folded = unicodedata.normalize("NFC", text.casefold())
    return "".join(c if unicodedata.category(c)[0] in "LM" else " " for c in folded).split()


def _clearly_more(lead: int, against: int) -> bool:
    return lead >= MIN_LEAD and lead >= LEAD_RATIO * against


def _east_asian(text: str) -> str | None:
    """The result for a page mostly in Chinese, Japanese or Korean script, else None."""
    scripts = collections.Counter(
        unicodedata.name(c, "").split(" ")[0] for c in text if c.isalpha()
    )
    hangul, kana = scripts["HANGUL"], scripts["HIRAGANA"] + scripts["KATAKANA"]
    total = scripts["CJK"] + hangul + kana
    if 2 * total <= scripts.total():
        return None
    if total < MIN_CHARACTERS:
        return UNCERTAIN
    if 2 * hangul > total:
        return "kor"
    if 5 * kana > total:
        return "jpn"
    simplified = sum(c in _SIMPLIFIED for c in text)
    traditional = sum(c in _TRADITIONAL for c in text)
    if _clearly_more(simplified, traditional):
        return "chi_sim"
    return "chi_tra" if _clearly_more(traditional, simplified) else UNCERTAIN


def detect_language(text: str) -> str:
    """The Tesseract code of the language ``text`` is written in, or ``uncertain``."""
    east_asian = _east_asian(text)
    if east_asian is not None:
        return east_asian
    tokens = _tokens(text)
    if len(tokens) < MIN_WORDS:
        return UNCERTAIN
    known = _known_words()
    evidence = {code: [t for t in tokens if t in words] for code, words in known.items()}
    best = max(evidence, key=lambda code: len(evidence[code]))
    if len(evidence[best]) < MIN_SHARE * len(tokens):
        return UNCERTAIN
    for code in known.keys() - {best}:
        lead = sum(token not in known[code] for token in evidence[best])
        against = sum(token not in known[best] for token in evidence[code])
        if not _clearly_more(lead, against):
            return UNCERTAIN
    return best


@dataclasses.dataclass(frozen=True, slots=True)
class LanguageReport:
    """What was found out about the pages of one document."""

    pages: tuple[str, ...] = ()  # in page order: an installed language or one of the states
    not_installed: tuple[str, ...] = ()  # hint: pages look like these languages
    not_selected: tuple[str, ...] = ()  # hint: installed and detected, but not configured

    def count(self, value: str) -> int:
        return self.pages.count(value)

    @property
    def languages(self) -> dict[str, int]:
        """Pages per detected language, the most frequent one first."""
        states = (UNCERTAIN, NOT_MEASURED)
        found = collections.Counter(value for value in self.pages if value not in states)
        return dict(found.most_common())


NO_LANGUAGES = LanguageReport()  # the detection was off


def build_report(
    values: Sequence[str],
    page_count: int,
    *,
    installed: Collection[str],
    configured: Collection[str],
) -> LanguageReport:
    """Turn the page values of the worker into a report.

    ``values`` come from the process that read the untrusted document. Anything but
    exactly one known value per page counts as not measured.
    """
    if len(values) != page_count or not PAGE_VALUES.issuperset(values):
        return LanguageReport((NOT_MEASURED,) * page_count)
    found = sorted(KNOWN_LANGUAGES.intersection(values))
    missing = tuple(code for code in found if code not in installed)
    return LanguageReport(
        tuple(UNCERTAIN if value in missing else value for value in values),
        missing,
        tuple(code for code in found if code in installed and code not in configured),
    )


def merge_reports(reports: Iterable[LanguageReport]) -> LanguageReport:
    found = list(reports)
    return LanguageReport(
        tuple(value for report in found for value in report.pages),
        tuple(sorted({code for report in found for code in report.not_installed})),
        tuple(sorted({code for report in found for code in report.not_selected})),
    )
