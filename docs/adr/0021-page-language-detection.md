# 0021 — Report the language of each page, do not act on it

- Status: accepted (issue #4; VISION §5, §8, §14)
- Date: 2026-12-25

## Context
The user configures the OCR languages. Documents can mix languages, and a missing language
is easy to overlook. VISION demands an evaluation per page, no conclusion from the first
page, and statistics that keep configured and detected languages apart.

Measured in `docs/benchmarks.md` "Page language detection":

- Frequent function words of the recognised text: 98 pages right, 42 abstained, 2 wrong of
  142, practically free. Letter trigrams: 9 wrong. Highest Tesseract confidence: 7.6 times
  the recognition time and wrong on 1 of 8 clean pages. Script detection (OSD) names
  scripts, not languages, and takes longer than recognising the (short) test page.
- Recognising a page again with the detected language first or alone changed the mean word
  accuracy from 96.3 % to 96.9 % or 96.6 %, with single pages getting worse.

Libraries, judged from their package pages in December 2026, not measured:

| Library | Why not |
| --- | --- |
| py3langid 0.4.0 | needs NumPy; 4.6 MB; licence of the model not stated |
| lingua 2.2.0 | about 170 MB per wheel |
| fast-langdetect 1.2.0 (fastText lid.176) | model is CC BY-SA 3.0; needs a native module and a downloader |
| langdetect 1.0.9 | last release 2021; no way to abstain; random unless seeded |
| gcld3 3.0.13, langid 1.1.6 | no wheels for current Python versions; last releases 2020 and 2016 |
| pycld2 0.42 | no Python 3.14 wheel found; 5 to 10 MB of native code |
| simplemma 2.0.0 | 19 MB of word data, sources under several licences |

## Decision
- **Own detector, no dependency** (`domain/language_detection.py`): share of function words
  from lists compiled for this project, or the script for Chinese, Japanese and Korean. At
  least 12 words, 20 % evidence, and a lead of 3 words and 3 : 1 over *every* other known
  language. Everything else is *uncertain*.
- **Compare with all known languages, report installed ones only.** Otherwise a French page
  would be the least bad installed language. A recognised language that is not installed
  becomes a hint and its pages count as uncertain. An installed one that is not selected
  gets a hint too.
- **Per page, over all pages.** Pages that keep their text, time out or fail are *not
  measured*, which is not the same as *uncertain*.
- **Report only.** Recognition always uses all configured languages in the usual order. No
  language is dropped, reordered or added.
- **Off by default**: setting `detect_page_languages`, CLI `--detect-languages`.
- **In the sandbox.** OCRmyPDF writes its text to the worker's private folder (its "sidecar"
  file), the worker judges it there and leaves only codes. The application opens that result
  only if it is a regular file of limited size, and accepts exactly one known value per
  page; otherwise the document is not measured. A failure never affects the copy.
- **Statistics format 2** counts pages per detected language beside the configured
  languages, with `uncertain` and `not_measured`. Version 1 files are upgraded, their pages
  count as not measured. A file of a newer version is left alone and reported.

## Consequences
- Pages in a script that no selected model can read stay uncertain, without a hint. OSD on
  uncertain pages could name the script. It is left out because of its cost and because it
  needs the page image inside an OCRmyPDF plugin.
- Close relatives of a known language that have no list are reported wrongly (Galician as
  Portuguese, Afrikaans as Dutch). Danish and Norwegian are often uncertain. Bosnian and
  Serbian in Latin script have no list of their own and may be reported as Croatian.
- An older release does not know statistics format 2: it starts new statistics.
