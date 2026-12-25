# Performance baseline (VISION §7)

Reproduce with `scripts/benchmark.py` (writes `reports/benchmark.json`). Compare future
runs with tolerances (e.g. ±25 % wall time on the same machine), never exact timings.

Baseline 2026-11-10 — Manjaro Linux x86-64, 20 logical CPUs, 31 GiB RAM, Python 3.12.13,
OCRmyPDF 17.14.1 / Tesseract 5.5.3, tessdata_fast 4.1.0 eng+deu, corpus 8 documents × 3
synthetic A4 pages at 200 dpi:

| Mode | Documents at once | Page jobs each | Wall time | Median per document | Peak RSS (process tree) |
| --- | --- | --- | --- | --- | --- |
| Sequential | 1 | 20 | 6.46 s | 0.80 s | 350 MiB |
| Fixed 2 | 2 | 10 | 3.65 s | 0.91 s | 578 MiB |
| Auto | 8 | 2 | 1.53 s | 1.41 s | 1497 MiB |

Observations: documents × page jobs never exceeds the CPU count; Auto's memory estimate
(768 MiB per document) is conservative against the measured ~190 MiB per active document.

## Executable size (PLAN M2b, steps 25–29)

Measured with `scripts/check_binary_size.py` (PyInstaller's own archive reader). The
pipeline's `size` stage fails above the **95 MB** budget. Every step kept all packaged
E2E tests green (real-life corpus, `docker stop`, terminal prompts, X11 launcher).

| Version | Step | One-file executable | Unpacked at start |
| --- | --- | --- | --- |
| 0.16.14 | baseline | 133.6 MB | 326.0 MB |
| 0.16.22 | runtime dependencies + PyInstaller only (no test/lint tools) | 130.6 MB | 318.7 MB |
| 0.17.0 | Tesseract 5.5.3 from source without libarchive/libxml2/ICU 70/OpenMP | 115.0 MB | 280.4 MB |
| 0.17.1 | strip native libraries; drop AVIF codec, unused lxml/setuptools, embedded Qt platforms and image formats | 102.0 MB | 237.9 MB |
| 0.17.2 | Qt's ICU 73.2 data rebuilt for the en/de UI (32 MB → 3.5 MB) | **90.8 MB (−32 %)** | 209.5 MB (−36 %) |

What remains is the irreducible core: Python (7.7 MB), Python modules (11.4 MB), Qt
(≈ 14 MB), OCRmyPDF's PDF stack (pdfium, qpdf, pdfminer CMaps, lxml, cryptography,
Pillow ≈ 25 MB), Tesseract + Leptonica and language data (≈ 10 MB). PyInstaller already
compresses every entry with zlib level 9; stronger codecs (xz ≈ −28 %) would need a
self-extracting wrapper or AppImage + FUSE, which stock Ubuntu 22.04+ lacks — rejected.

Behaviour unchanged by the trimmed ICU data: German and numeric collation, root collation
for other scripts, case mapping (ß, Turkish İ), time zones and German dates are identical
(compared with the original library). Only Qt's legacy charset decoders (e.g. Shift-JIS)
are gone; Searchify never uses them (file names are UTF-8, text is handled by Python).

## Recognition quality (PLAN step 31)

Measured against full ground truth, not keywords: word accuracy = share of ground-truth
words recognised in order, character similarity = difflib ratio (both case-insensitive,
punctuation ignored). Gated by `tests/integration/test_ocr_quality.py` (development
setup), `test_recognition_quality_of_the_packaged_engine` (shipped Linux executable)
and `test_image_recognition_quality` (Docker image). Default settings
(English + German, tessdata_fast 4.1.0).

| Document | Before 0.18.1 (`eng` first) | Since 0.18.1 (`deu` first) | Gate |
| --- | --- | --- | --- |
| Synthetic English, 70 words (DejaVu Sans/Serif, 150/200/300 dpi) | 100 % | 100 % | ≥ 98 % words |
| Synthetic German with ä ö ü ß, 55 words (DejaVu Sans/Serif, 150/200/300 dpi) | **92.7–100 %** ("für" → "fur", "beträgt" → "betragt") | **100 %** | ≥ 98 % words |
| German page with scanner defects: skewed, noisy, blurred, low contrast | — | ≥ 90 % | ≥ 90 % words |
| Real 1950 Bundesgesetzblatt page, 346 words, vs. its published text layer | 94.2 % words / 98.8 % chars | 94.2 % / 98.8 % | ≥ 92 % / ≥ 98 % |
| Real English memos and certificate 1929–1967 (keywords) | all found | all found | all keywords |

Why `deu` first: Tesseract tries the models in order and the English model has no
umlauts, so lines it attributes to English lose them. German first changes nothing on
English or on the real documents above. The engine now always passes English last
(`recognition_order`), independent of how the language list is saved. With the old order
the gate fails (verified).

The earlier synthetic German fixtures avoided umlauts ("dreissig") because Pillow's built-in
font cannot draw them, so this was not caught before; the quality documents use the
DejaVu fonts in `tests/fixtures/fonts` (provenance in `SOURCES.md`). Old print stays
below 100 %: ligatures, hyphenation and 1950s typefaces cause the remaining misses.

### Other scripts (ADR 0018)

Measured on 2026-12-24 with the installable packs (tessdata_fast 4.1.0), Tesseract 5.5.5
and OCRmyPDF 17.14.2 on Linux, through the whole workflow with default settings and only
the language of the page selected. The text is read back from the finished PDF.
**One clean, synthetic page of three lines per script at 300 dpi**
(`tests/fixtures/languages`): 100 % here does not promise the same for real scans.

| Language | Script | Characters | Words | Gate (characters / words) |
| --- | --- | --- | --- | --- |
| `pol` | Latin with diacritics | 100 % | 100 % | ≥ 95 % / ≥ 90 % |
| `rus` | Cyrillic | 100 % | 100 % | ≥ 95 % / ≥ 90 % |
| `ell` | Greek | 100 % | 86.7 % | ≥ 95 % / ≥ 80 % |
| `ara` | Arabic, right to left | 100 % | 100 % | ≥ 95 % / ≥ 90 % |
| `heb` | Hebrew, right to left | 100 % | 100 % | ≥ 95 % / ≥ 90 % |
| `hin` | Devanagari | **93.8 %** | **75.0 %** | ≥ 90 % / ≥ 65 % |
| `chi_sim` | Chinese | 100 % | not counted | ≥ 95 % |
| `jpn` | Japanese | 100 % | not counted | ≥ 95 % |
| `kor` | Korean | **61.8 %** | not counted | ≥ 55 % |

Characters = 1 − edit distance / length, without white space, in reading order, so text
stored in the wrong direction scores low. Words = found in order; not gated for Chinese,
Japanese and Korean.

- **Korean is weak.** Tesseract's automatic page layout analysis cuts off the ends of the
  lines. With another layout mode (`--psm 4` or `6`) Tesseract read the same page without an
  error, so the model is not the cause. The spaces between words are missing in the
  extracted text too, so a search for several words will probably fail (not tried).
- **Hindi is weak in the finished PDF.** Tesseract alone read the page without an error, but
  in the text layer some words with the vowel sign ि contain stray characters. `pdftotext`
  splits such words as well, so a search will probably miss them (not tried in a viewer).
- **Greek** sometimes loses the space between two words, here twice.
- **Fonts matter.** OCRmyPDF writes the text layer with an installed Noto font for the
  script and otherwise with its own font without visible glyphs. This machine has the Noto
  fonts. The Docker image and the CI setup do not install them, and results there have not
  been measured.
- The other 23 installable languages have no quality test.

`reports/language-quality/` holds the figures, the text and the PDFs of the last run.

## Existing-text cross-check (PLAN step 34, ADR 0013)

Agreement between a PDF's existing text and a fresh recognition of up to 3 pages
(`TesseractTextChecker`, eng+deu, 200 dpi; Dice coefficient of the word multisets).

| Document | Agreement | Verdict |
| --- | --- | --- |
| Scan with a correct invisible OCR layer (synthetic) | 100 % | good |
| Born-digital text (synthetic, Helvetica) | 100 % | good |
| Scan whose OCR layer has one of three lines garbled | 63 % | doubtful |
| Scan with a fully garbled OCR layer | 0 % | poor |
| Real 1950 Bundesgesetzblatt, publisher's text layer, 2 pages | 86 % | good |

Time: rendering a dense 1950 page at 200 dpi 0.8 s, recognizing it 2.6 s with a
single-threaded Tesseract; the sampled pages are recognized in parallel. The system
Tesseract with OpenMP took 10.0 s for the same page when not limited to one thread
(`OMP_THREAD_LIMIT=1` is set for the check, like OCRmyPDF does for conversions).

## OCR engine comparison (#5, ADR 0020)

Reproduce with `scripts/compare_engines.py`. Add
`--rapidocr-python /path/to/venv/bin/python` to measure RapidOCR on the same page images; that
environment needs `rapidocr` and `onnxruntime`. The images go straight to the engine, without
deskew and without the PDF step, therefore the numbers differ slightly from the section above.

**Measured** on 2026-12-25, Manjaro Linux x86-64, 20 logical CPUs, both engines on the same page
images in one run: Tesseract 5.5.5 (system package, tessdata_fast 4.1.0, `deu+eng`, one thread)
and RapidOCR 3.10.1 with the models in its wheel on ONNX Runtime 1.32.0. Other builds were
running on the machine, so only CPU time is given, and small differences in it mean nothing.

| Pages | Engine | Words (mean / worst) | Characters | Words with ä ö ü ß exact | Word box overlap | CPU s per page |
| --- | --- | --- | --- | --- | --- | --- |
| German clean (6: 2 fonts × 3 resolutions) | Tesseract | 100 % / 100 % | 100 % | 100 % | 95.5 % | 0.75 |
| | RapidOCR | 100 % / 100 % | 100 % | 100 % | 59.3 % | 23.28 |
| German with scanner defects (4) | Tesseract | 99.6 % / 98.2 % | 99.9 % | 96.4 % | — | 0.74 |
| | RapidOCR | **100 % / 100 %** | 100 % | **100 %** | — | 28.79 |
| English clean (6) | Tesseract | 100 % / 100 % | 100 % | — | 95.5 % | 0.81 |
| | RapidOCR | 100 % / 100 % | 100 % | — | 57.2 % | 13.54 |
| English with scanner defects (4) | Tesseract | **99.3 % / 97.1 %** | 100.0 % (rounded) | — | — | 0.56 |
| | RapidOCR | 96.8 % / 87.1 % | 98.3 % | — | — | 33.45 |
| Real 1950 Bundesgesetzblatt page (1) | Tesseract | **94.8 %** | 98.7 % | 86.1 % | — | 4.42 |
| | RapidOCR | 56.1 % | 61.3 % | 86.1 % | — | 23.34 |
| Real English pages 1929–1967 (3) | Tesseract | all keywords found | — | — | — | 2.07 |
| | RapidOCR | all keywords found | — | — | — | 8.48 |

Peak memory: 95 MiB for a Tesseract process, 681 MiB for RapidOCR. *Exact* words must match in
case, punctuation and every letter; the other columns ignore case and punctuation. *Word box
overlap* is the intersection over union with the position where the word was drawn; it decides
how well a selection or a search hit fits the page.

RapidOCR is a little better on the German pages with defects, and clearly worse on the dense real
page, on English pages with defects and in the word positions. The real page is a single
document, and why RapidOCR loses text there was not examined. The corpus contains no tables or
columns of numbers, which is the strength the OCRmyPDF documentation claims for it [1].

| | Tesseract | RapidOCR 3.10.1 (documentation, read 2026-12-24) |
| --- | --- | --- |
| Additional install size | none | about 340 MB [1] |
| Licence of the code | Apache-2.0 | Apache-2.0 [2]; ONNX Runtime MIT [3] |
| Licence of the models | Apache-2.0 | Apache-2.0 according to the project's README, derived from PaddleOCR [4] |
| Offline | yes | English and German models are in the wheel; the page orientation model and other scripts are downloaded on first use [1] |

Other candidates, from documentation only. Not measured, because each needs a much larger
runtime or has no clear model licence, and none was installed:

| Candidate | Latest release (PyPI) | Code | Model weights | Remarks |
| --- | --- | --- | --- | --- |
| [EasyOCR](https://github.com/JaidedAI/EasyOCR) | 1.7.2, 2024-09-24 | Apache-2.0 | not stated on the pages read | PyTorch; downloads models; no release for over two years |
| [docTR](https://github.com/mindee/doctr) | 1.2.0, 2026-11-24 | Apache-2.0 | not stated on the pages read | PyTorch; maintained |
| [Kraken](https://github.com/mittagessen/kraken) | 7.3, 2026-12-04 | Apache-2.0 | not stated on the pages read | the user has to choose and fetch a model; maintained |
| [Surya](https://github.com/datalab-to/surya) | 0.24.1, 2026-12-04 | Apache-2.0 | modified OpenRAIL-M with commercial limits | 689M-parameter model behind a vLLM or llama.cpp server; downloads 1.4 GB |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | 3.8.0, 2026-12-03 | Apache-2.0 | not stated on the pages read | same model family as RapidOCR, with a heavier runtime; maintained |

[1]: https://ocrmypdf.readthedocs.io/en/latest/cookbook.html
[2]: https://pypi.org/project/rapidocr/
[3]: https://pypi.org/project/onnxruntime/
[4]: https://github.com/RapidAI/RapidOCR

## Page language detection (ADR 0021)

Reproduce with `scripts/evaluate_language_detection.py --packs FOLDER` (a folder with the
tessdata_fast 4.1.0 files of all 34 languages). Measured 2026-12-25 on Linux x86-64, Python
3.14.10, Tesseract 5.5.5, one thread per Tesseract, 8 pages at a time, 200 dpi. The texts are
`tests/detection_texts.py`; the thresholds were chosen on other texts
(`tests/detection_development.py`) and not changed afterwards. "Right" includes answering
*uncertain* where no language is the right answer.

| Pages (right / abstained / wrong) | Count | Function words | Letter trigrams |
| --- | --- | --- | --- |
| 27 languages, own model | 27 | 25 / 2 / 0 | 23 / 4 / 0 |
| Skewed, noisy, blurred, low contrast (8 languages each) | 32 | 32 / 0 / 0 | 24 / 8 / 0 |
| Pages of a document in 4 languages, all 4 configured | 4 | 4 / 0 / 0 | 3 / 1 / 0 |
| Latin script, read with German + English only | 20 | 15 / 5 / 0 | 15 / 5 / 0 |
| Cyrillic and Greek, read with German + English only | 5 | 0 / 5 / 0 | 0 / 4 / 1 |
| Script samples (Arabic, Hebrew, Hindi, CJK, …), own model | 9 | 7 / 2 / 0 | 7 / 2 / 0 |
| Rotated by 90° or 180°, not corrected | 16 | 2 / 14 / 0 | 0 / 12 / 4 |
| First 8 words only | 8 | 0 / 8 / 0 | 0 / 8 / 0 |
| Invoices with hardly any sentences | 4 | 0 / 4 / 0 | 1 / 1 / 2 |
| Blank, noisy blank, German and English on one page | 3 | 3 / 0 / 0 | 3 / 0 / 0 |
| Languages without a profile | 6 | 4 / 0 / **2** | 4 / 0 / 2 |
| Real scans 1929–1967 | 8 | 6 / 2 / 0 | 3 / 5 / 0 |
| **All** | 142 | **98 / 42 / 2** | 83 / 50 / 9 |

The two wrong answers are Galician → Portuguese and Afrikaans → Dutch.

| Method | Extra time, relative to recognising the page (median) |
| --- | --- |
| Function words | 0.0005 |
| Script detection (OSD) | 1.7 |
| One recognition per candidate, 8 candidates | 7.6 |

- **Highest Tesseract confidence** was right on 7 of 8 clean pages and took French for Dutch.
- **OSD** named the right script on every page with text except one real scan (Fraktur
  instead of Latin), but cannot tell languages apart. Its own confidence was as low as 0.5
  for right answers.
- The letter trigrams come from the word lists inside the packs, which have no frequencies;
  trigrams from a corpus could do better.

**Would using the result improve recognition?** Word accuracy on 24 pages in German,
English, French and Polish (clean, short and with four scanner defects):

| Languages given to Tesseract | Mean | Lowest page |
| --- | --- | --- |
| All four as configured | 96.3 % | 47.6 % |
| Detected language first, then the others | 96.9 % | 47.6 % |
| Detected language only | 96.6 % | 47.6 % |

The results differ on 8 of the 24 pages, by a few words and in both directions, and every
page would have to be recognised twice. That does not justify changing recognition.

Limits: 142 pages, few texts per language, two related fonts for most of them, texts not
proofread by native speakers. The figures compare methods; they are not accuracy rates for
everyday documents.
