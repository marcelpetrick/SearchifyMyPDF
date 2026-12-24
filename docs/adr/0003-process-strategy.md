# 0003 — One engine process per document, shared CPU budget

- Status: accepted
- Date: 2026-11-09

## Context
Cancel must stop active work cleanly (VISION §3.4); nested parallelism must not multiply
CPU/memory (§7); a frozen app must not relaunch its GUI by accident (§9).

## Decision
- The workflow runs up to *N* document jobs in a thread pool; each job starts **one
  child process** (`searchify-pdf --searchify-engine-worker <json>` when frozen,
  `python -m searchify_pdf.engines.worker` from source) in its own session.
- Cancel/timeout: `SIGTERM` to the process group, `SIGKILL` after 3 s (psutil tree kill
  on non-POSIX).
- Console keys: on Windows Ctrl+C and Ctrl+Break reach every process of a console. Workers
  and the PDF service get a console of their own without a window (`CREATE_NO_WINDOW`), so
  only the application reacts and ends them. It waits for results in short steps, because
  Python on Windows runs signal handlers only between lock waits.
- Budget: `documents × page_jobs ≤ cpu_count`; OCRmyPDF page workers are threads and
  Tesseract runs with `OMP_THREAD_LIMIT=1`.
- Auto = min(cpu/2, available memory / 768 MiB, 8, number of documents).
- The worker flag is handled before any UI import.

## Consequences
Crashes in OCR cannot take down the UI; no orphaned Tesseract processes (tested).
If the application itself is killed (or its terminal window is closed), a running worker goes
on with its document unattended and without the timeout; the next run removes the leftover
staging file. On Windows this is new with the separate console: before, closing the console
also ended the workers. A job object that ends them with the application would close the gap.
