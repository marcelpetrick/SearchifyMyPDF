# 0020 — Additional OCR engines

- Status: accepted; RapidOCR was measured and is not added (#5)
- Date: 2026-12-25

## Context
VISION §14 asks for another engine behind the `OcrEngine` protocol without changes to UI or
workflow, and for a comparison of accuracy, speed and licences. The most plausible candidate is
RapidOCR (PP-OCRv6 models on ONNX Runtime): permissive licences, no PyTorch, German and English
models in its wheel. The pinned OCRmyPDF 17.16.0 already contains an adapter for it
(`ocr_engine="rapidocr"`), so no recognizer code of our own would be needed.

## Evidence
[`docs/benchmarks.md`](../benchmarks.md#ocr-engine-comparison-5-adr-0020) has the numbers.
Both engines read the same page images. RapidOCR is slightly better on German pages with scanner
defects (100 % instead of 99.6 % of the words). It is worse on English pages with defects (96.8 %
instead of 99.3 %) and reads 56.1 % instead of 94.8 % of the real 1950 page. Its word boxes overlap
the true positions by 57–59 % instead of 95.5 %. It took 4 to 60 times the CPU time and 681 MiB
instead of 95 MiB, and needs about 340 MB of additional packages.

## Decision
1. **No second engine and no new dependency.** For the documents this application is made for,
   RapidOCR is not better overall and costs far more time, memory and disk space.
2. **Keep the way open, and prove it.** `tests/integration/test_second_engine.py` runs a test-only
   engine through the unchanged workflow and command line, in the real sandboxed worker, with
   Tesseract not on the `PATH`. It needed these corrections:
   - The CLI and the UI each named the concrete engine. `engines/default.py` is now the only place.
   - The worker always used Tesseract. `worker.main` accepts `plugins` and `ocr_engine`. They come
     from the command that starts the worker, not from the request, so a request cannot load code.
     Plugins are imported before the sandbox closes; one that is missing gives `engine_missing`.
   - The protocol now says that `run` itself refuses what the engine cannot do. The workflow does
     not read `supports_redo`.
   PDF handling, sandbox, cancel, timeout, validation and publication stay the same.

## When to look at RapidOCR again
The corpus has no pages with tables and columns of numbers, the strength claimed for RapidOCR. If
users need those, add such pages and run `scripts/compare_engines.py --rapidocr-python …` again.
It is worth an optional extra for source and pip installations if it is clearly better on them
and no longer loses text on dense pages. That work would still have to solve:
- **Selection:** a setting, a CLI option and `default_engine` taking the settings. That touches the
  settings page once; the workflow stays as it is.
- **No download at run time:** OCRmyPDF's adapter fetches an orientation model from Hugging Face
  when pages are rotated, and models for other scripts from ModelScope. Readiness has to limit
  the languages, and rotation needs the model in advance. The Linux sandbox blocks the network
  in any case.
- **Memory:** the scheduler assumes 768 MiB per document whatever the engine, and OCRmyPDF's page
  threads each load their own models. The protocol has no way to state the need yet.
- **Text cross-check (#6):** it uses Tesseract. Another engine returns `None` and the quality is
  then shown as unknown.
- **Executable:** not bundled, because of the 95 MB budget.

## Consequences
- Users see no difference.
- Swapping the engine is covered by a test, so a new assumption about Tesseract in the workflow,
  the CLI or the worker fails there. The UI is not run with the test engine; it gets its engine
  from the same factory.
