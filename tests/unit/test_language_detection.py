# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""Page language detection: decisions, thresholds, untrusted input, reporting (#4)."""

import json
import os
from pathlib import Path

import pytest

from searchify_pdf.domain import language_detection as detection
from searchify_pdf.domain.jobs import BatchSummary, JobResult, Outcome, PageCounts, Reason
from searchify_pdf.domain.language_detection import (
    NO_LANGUAGES,
    NOT_MEASURED,
    UNCERTAIN,
    LanguageReport,
    build_report,
    detect_language,
)
from searchify_pdf.domain.settings import UiLanguage
from searchify_pdf.engines import page_languages
from searchify_pdf.i18n import language_report_lines
from searchify_pdf.storage.statistics import (
    Statistics,
    StatisticsError,
    StatisticsRepository,
    record,
)
from tests.detection_development import DEVELOPMENT
from tests.detection_texts import HELD_OUT, SPARSE, UNSUPPORTED
from tests.language_samples import SAMPLES

DE = UiLanguage.GERMAN
GERMAN, ENGLISH, FRENCH = (HELD_OUT[code] for code in ("deu", "eng", "fra"))


@pytest.mark.parametrize("code", sorted(DEVELOPMENT))
def test_development_texts(code: str) -> None:
    assert detect_language(DEVELOPMENT[code]) == code


@pytest.mark.parametrize("code", sorted(HELD_OUT))
def test_held_out_texts_are_right_or_uncertain(code: str) -> None:
    """Danish and Norwegian share almost all function words: abstaining is correct."""
    allowed = {code, UNCERTAIN} if code in {"dan", "nor"} else {code}
    assert detect_language(HELD_OUT[code]) in allowed


@pytest.mark.parametrize("code", sorted(SAMPLES))
def test_other_scripts_are_never_mistaken(code: str) -> None:
    allowed = {code, UNCERTAIN} if code in {"rus", "heb"} else {code}
    assert detect_language(SAMPLES[code].text) in allowed


@pytest.mark.parametrize("text", [*SPARSE.values(), "", " \n", "2025 12,50", "The end of it"])
def test_too_little_text_is_uncertain(text: str) -> None:
    assert detect_language(text) == UNCERTAIN


@pytest.mark.parametrize("name", sorted(set(UNSUPPORTED) - {"Galician", "Afrikaans"}))
def test_languages_without_a_profile_are_uncertain(name: str) -> None:
    assert detect_language(UNSUPPORTED[name]) == UNCERTAIN


def test_close_relatives_without_a_profile_are_a_known_limit() -> None:
    """Documented in ADR 0021; remove the limitation there when this changes."""
    assert detect_language(UNSUPPORTED["Galician"]) == "por"
    assert detect_language(UNSUPPORTED["Afrikaans"]) == "nld"


def test_two_languages_on_one_page_are_uncertain() -> None:
    assert detect_language(f"{GERMAN}\n{ENGLISH}") == UNCERTAIN


def test_a_page_needs_twelve_words() -> None:
    words = ["the", "of", "which", "their", *["Zzyx"] * 8]
    assert detect_language(" ".join(words)) == "eng"
    assert detect_language(" ".join(words[:-1])) == UNCERTAIN


def test_a_fifth_of_the_words_must_be_evidence() -> None:
    evidence = ["the", "which", "their", "would"]
    assert detect_language(" ".join([*evidence, *["zzyx"] * 16])) == "eng"
    assert detect_language(" ".join([*evidence, *["zzyx"] * 17])) == UNCERTAIN


def test_three_words_must_separate_the_best_two_languages() -> None:
    filler = ["zzyx"] * 6
    # English and nobody else, then words of English and German alike
    assert detect_language(" ".join(["the", "which", "their", *["in", "was", "an"], *filler])) == (
        "eng"
    )
    assert detect_language(" ".join(["the", "which", *["in", "was", "was", "an"], *filler])) == (
        UNCERTAIN
    )


def test_the_lead_must_be_three_to_one() -> None:
    english, german = ["the", "which", "their", "would", "should"], ["und", "der"]
    filler = ["zzyx"] * 6
    assert detect_language(" ".join([*english, "they", *german, *filler])) == "eng"
    assert detect_language(" ".join([*english, *german, *filler])) == UNCERTAIN


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("這個國家的學生們說他們會在車站等候老師來開門時間還長", "chi_tra"),
        ("这个国家的学生们说他们会在车站等候老师来开门时间还长", "chi_sim"),
        ("這國說們車" + "这国说们车" + "人" * 20, UNCERTAIN),  # both standards
        ("這國" + "人" * 20, UNCERTAIN),  # two telling characters are too few
        ("人" * 19, UNCERTAIN),
        ("这国说" + "人" * 16, UNCERTAIN),
        ("这国说" + "人" * 17, "chi_sim"),
        ("人" * 16 + "の" * 4, UNCERTAIN),
        ("人" * 15 + "の" * 5, "jpn"),
        ("人" * 10 + "한" * 10, UNCERTAIN),
        ("人" * 10 + "한" * 11, "kor"),
        ("カ" * 20, "jpn"),
    ],
)
def test_east_asian_scripts(text: str, expected: str) -> None:
    assert detect_language(text) == expected


def test_some_foreign_characters_do_not_change_a_page() -> None:
    assert detect_language(f"{ENGLISH} 人人人人人人人人人人人人人人人人人人人人人人") == "eng"
    assert detect_language("人" * 20 + "x" * 20) == UNCERTAIN  # half is not "mostly"


def test_report_separates_all_states() -> None:
    values = ["deu", "eng", "deu", "fra", "spa", UNCERTAIN, NOT_MEASURED]
    report = build_report(values, 7, installed=("deu", "eng", "spa"), configured=("deu", "eng"))
    assert report.pages == ("deu", "eng", "deu", UNCERTAIN, "spa", UNCERTAIN, NOT_MEASURED)
    assert report.languages == {"deu": 2, "eng": 1, "spa": 1}
    assert next(iter(report.languages)) == "deu"
    assert (report.not_installed, report.not_selected) == (("fra",), ("spa",))
    assert report.count(UNCERTAIN) == 2 and report.count(NOT_MEASURED) == 1


@pytest.mark.parametrize("values", [(), ("deu",), ("deu",) * 3, ("deu", "../etc"), ("deu", "osd")])
def test_untrusted_values_are_not_measured(values: tuple[str, ...]) -> None:
    report = build_report(values, 2, installed=("deu",), configured=("deu",))
    assert report == LanguageReport((NOT_MEASURED, NOT_MEASURED))


def test_report_texts() -> None:
    assert language_report_lines(NO_LANGUAGES) == []
    report = LanguageReport(("eng", "deu", "deu", UNCERTAIN, NOT_MEASURED), ("fra",), ("spa",))
    english = language_report_lines(report)
    assert english[0] == "Page languages: German 2, English 1, uncertain 1, not measured 1"
    assert "French" in english[1] and "not installed" in english[1]
    assert "Spanish" in english[2] and "not selected" in english[2]
    german = language_report_lines(LanguageReport((UNCERTAIN,), ("fra",)), DE)
    assert german[0] == "Seitensprachen: unsicher 1" and "Französisch" in german[1]


# --- between worker and application -----------------------------------------------------


def test_sidecar_is_judged_page_by_page() -> None:
    """Never from the first page: English cover, German text, kept pages, French."""
    pages = [ENGLISH, GERMAN, "[OCR skipped on page(s) 3-5]", FRENCH, "[skipped page]", ""]
    pages.append("[OCR skipped on page(s) 9]")
    assert page_languages.judge_pages("\f".join(pages)) == [
        "eng",
        "deu",
        *[NOT_MEASURED] * 3,
        "fra",
        NOT_MEASURED,
        UNCERTAIN,
        NOT_MEASURED,
    ]


def test_forged_skip_ranges_stay_bounded() -> None:
    assert page_languages.judge_pages("[OCR skipped on page(s) 9-1]") == []
    huge = page_languages.judge_pages("[OCR skipped on page(s) 1-999999]")
    assert len(huge) == page_languages.MAX_PAGES


def test_record_and_read(tmp_path: Path) -> None:
    (tmp_path / page_languages.SIDECAR).write_text(f"{GERMAN}\f{ENGLISH}", encoding="utf-8")
    page_languages.record(tmp_path)
    assert page_languages.read_result(tmp_path) == ("deu", "eng")
    assert "Bäcker" not in (tmp_path / page_languages.RESULT).read_text()


def test_a_failed_detection_is_only_logged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page_languages.record(tmp_path)  # no sidecar
    (tmp_path / page_languages.SIDECAR).write_bytes(b"\xff\xfe\xfa")
    page_languages.record(tmp_path)
    assert capsys.readouterr().out.count("page languages not measured") == 2
    assert page_languages.read_result(tmp_path) == ()


@pytest.mark.parametrize("data", [b"", b"{}", b'["deu", 1]', b"[" * 100_000, b"\xff"])
def test_malformed_results_are_ignored(tmp_path: Path, data: bytes) -> None:
    (tmp_path / page_languages.RESULT).write_bytes(data)
    assert page_languages.read_result(tmp_path) == ()


def test_oversized_and_unreadable_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = tmp_path / page_languages.RESULT
    result.write_text('["deu"]')
    monkeypatch.setattr(page_languages, "MAX_RESULT_BYTES", 7)
    assert page_languages.read_result(tmp_path) == ("deu",)
    monkeypatch.setattr(page_languages, "MAX_RESULT_BYTES", 6)
    assert page_languages.read_result(tmp_path) == ()

    def fail(*_args: object, **_kwargs: object) -> None:
        raise PermissionError

    monkeypatch.setattr(Path, "open", fail)
    assert page_languages.read_result(tmp_path) == ()


@pytest.mark.skipif(os.name != "posix", reason="symbolic links and pipes")
def test_only_regular_files_are_opened(tmp_path: Path) -> None:
    """A worker taken over by a document can't point at other files or block the app."""
    result = tmp_path / page_languages.RESULT
    (tmp_path / "other.json").write_text('["deu"]')
    result.symlink_to(tmp_path / "other.json")
    assert page_languages.read_result(tmp_path) == ()
    result.unlink()
    os.mkfifo(result)
    assert page_languages.read_result(tmp_path) == ()


# --- statistics -------------------------------------------------------------------------


def _result(pages: int, report: LanguageReport, outcome: Outcome = Outcome.CONVERTED) -> JobResult:
    counts = PageCounts(inspected=pages, ocr_processed=pages)
    return JobResult(0, Path("a.pdf"), None, outcome, Reason.OK, pages=counts, languages=report)


def test_statistics_count_detected_apart_from_configured() -> None:
    summary = BatchSummary(
        (
            _result(4, LanguageReport(("deu", "deu", UNCERTAIN, NOT_MEASURED), ("fra",))),
            _result(3, NO_LANGUAGES),  # detection off
            _result(2, LanguageReport(("eng", "deu"), ("fra", "ita"), ("spa",))),
        )
    )
    stats = record(Statistics(), summary, ("eng",), "a")
    assert stats.languages == {"eng": 3}
    assert stats.detected_pages == {"deu": 3, "eng": 1, UNCERTAIN: 1, NOT_MEASURED: 4}
    again = record(stats, summary, ("eng",), "b")
    assert again.detected_pages["deu"] == 6 and stats.detected_pages["deu"] == 3
    merged = summary.languages
    assert len(merged.pages) == 6
    assert (merged.not_installed, merged.not_selected) == (("fra", "ita"), ("spa",))


def test_version_1_statistics_are_kept(tmp_path: Path) -> None:
    repo = StatisticsRepository(tmp_path)
    old = {"schema_version": 1, "attempted": 5, "languages": {"deu": 5}, "batch_ids": ["x"]}
    repo.path.write_text(json.dumps({**old, "pages": {"inspected": 12}}))
    summary = BatchSummary((_result(1, LanguageReport(("deu",))),))
    assert repo.record_batch(summary, ["deu"], "y") == ""
    stats = repo.load()
    assert stats.attempted == 6 and stats.languages == {"deu": 6}
    assert stats.detected_pages == {NOT_MEASURED: 12, "deu": 1}
    assert json.loads(repo.path.read_text())["schema_version"] == 2


def test_statistics_of_a_newer_version_are_not_overwritten(tmp_path: Path) -> None:
    repo = StatisticsRepository(tmp_path)
    repo.path.write_text('{"schema_version": 3, "attempted": 9}')
    summary = BatchSummary((_result(1, NO_LANGUAGES),))
    assert repo.record_batch(summary, ["deu"]) == "schema_too_new"
    assert json.loads(repo.path.read_text())["attempted"] == 9


@pytest.mark.parametrize("version", [None, True, "2", 0, 1.5])
def test_invalid_statistics_versions(version: object) -> None:
    with pytest.raises(StatisticsError, match="schema_invalid"):
        Statistics.from_json({"schema_version": version})


def test_every_page_value_has_a_name() -> None:
    from searchify_pdf.i18n import MESSAGES

    for value in detection.KNOWN_LANGUAGES:
        assert f"lang.{value}" in MESSAGES
