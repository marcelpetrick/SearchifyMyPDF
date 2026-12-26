# PLAN.md — implementation plan for Searchify PDF

Derived from [`VISION.md`](VISION.md). Requirement IDs (A01–A20) refer to VISION §15.
Status legend: ✅ done · 🟡 partial / limited evidence · ⏳ deferred (tracked as issue) · ❌ open.

## Decisions taken up front (details in `docs/adr/`)

| Topic | Decision | ADR |
| --- | --- | --- |
| Python baseline | 3.12 (still supported on Windows 10; tested on 3.12 + 3.13) | 0001 |
| GUI toolkit | PySide6-Essentials (LGPL-3.0, Qt Widgets, offscreen-testable) | 0001 |
| Bundler | PyInstaller one-file Linux executable built in an Ubuntu 22.04 container (glibc 2.35 baseline) bundling Tesseract, its libraries and eng/deu/osd data | 0002 |
| Process strategy | One engine **subprocess** per document (own session/process group) so cancel can kill the whole tree; shared CPU budget | 0003 |
| Output atomicity | Stage in destination dir → validate → `os.replace` (overwrite) or `os.link` no-clobber with lock-guarded rename fallback | 0004 |
| Native drop | Linux `.desktop` launcher (`Exec=… %F`, PDF + folder MIME types); window drag & drop; file/folder pickers as fallback | 0005 |
| Language data | tessdata_fast 4.1.0 eng + deu + osd, pinned by SHA-256 | 0006 |
| Licensing | Project GPL-3.0-or-later; component inventory generated at build | 0007 |
| Settings/statistics storage | Versioned JSON beside the app (`searchify-pdf.settings.json`, `searchify-pdf.statistics.json`); user profile only after an explicit opt-in | 0008, 0012 |
| Generated-file detection & override | Suffix (current + previous) + PDF metadata marker | 0009 |

## Milestones

### M0 — preparation
1. Repo scaffold, GPLv3, AGENTS/PLAN, version + changelog tooling.
2. `localPipeline.sh` (format, lint, types, tests, coverage, build, packaged E2E, Docker).
3. GitHub Actions mirroring the pipeline.

### M1 — Linux vertical slice (MVP)
4. Domain: settings model + validation, policies, path mapping, outcomes/events.
5. Storage: portable settings repository (atomic, versioned, migrations, stale detection).
6. Discovery: recursive, symlink rules, generated-copy exclusion, collisions.
7. PDF inspection: page text, encryption, signatures.
8. Engine interface + OCRmyPDF adapter in subprocess worker.
9. Publisher: staging, validation, locks, overwrite/no-clobber.
10. Scheduler: auto/sequential/fixed, cancellation, timeouts.
11. Workflow: settings snapshot, policy decisions, prompts, summary.
12. CLI (non-interactive Ask handling, exit codes).
13. Qt UI: convert view, settings, save/close, progress, cancel, about/licenses.
14. Packaging: PyInstaller binary with bundled Tesseract; packaged E2E in a clean container.
15. Release workflow: publish tested artifacts with checksums and component inventories,
    then download and verify them. Manual runs can rehearse the process with a draft.

### M2 — Linux hardening
16. i18n English/German, light/dark themes, accessibility basics.
17. Optional statistics (off by default, medians, reset).
18. Fault/adversarial tests, red-team review notes (`docs/security-review.md`).
19. Mutation testing baseline (`docs/mutation-baseline.md`) + scheduled workflow.
20. Docker image (CLI) published to GHCR.
    Verified on 2026-11-27 with the public `0.27.2` tag. A pull with an empty Docker
    configuration succeeded, and an offline Compose service produced searchable text
    from a synthetic scan. The source checksum matched after conversion.

### M2b — Test depth and a smaller executable (requested 2026-11-10)
Goal: prove more behaviour **on the shipped artifacts**, then shrink the Linux executable
drastically **without losing any functionality** (all E2E tests stay green unchanged).

Baseline (0.16.14): `searchify-pdf-0.16.14-linux-x86_64` = **133.6 MB** (788 entries,
326 MB unpacked). Largest avoidable parts, measured with the PyInstaller archive reader:
two ICU data copies (Qt ICU 73: 12.3 MB; Ubuntu ICU 70: 11.7 MB, pulled only by
Tesseract → libarchive → libxml2), dev tools leaking into the bundle (hypothesis,
mypy's `ast_serialize`, setuptools), unused optional codecs (Pillow AVIF), unstripped
native libraries (−20 MB unpacked). PyInstaller only supports zlib; xz would give
~96 MB but needs a self-extracting wrapper or AppImage/FUSE → rejected (UX, FUSE missing
on stock Ubuntu 22.04+).

Test data and E2E (first, so they guard the size work):
21. **Fixtures:** more real-life public-domain / CC scans (different eras, layouts and
    languages incl. German) with provenance in `tests/fixtures/real/SOURCES.md`; more
    synthetic variants (skew, noise, low resolution, landscape, two columns, long
    documents) in `tests/synthetic.py` and `scripts/generate_samples.py`.
22. **Packaged E2E:** the binary converts the real-life corpus (expected words found);
    `docker stop` cancels a packaged run cleanly (exit 1, no leftovers); interactive
    terminal prompts (replace/skip/apply-to-all) through a pseudo-terminal.
23. **Docker image E2E:** the same scenarios against the published image (corpus,
    `/config` settings, `docker stop` cancel, non-root, offline).
24. **Desktop launcher E2E:** install the desktop entry and launch it through
    `gio launch` with files on a real X server (Xvfb) — exercises the `%F` path a file
    manager uses. A physical drag in GNOME/KDE stays a manual check (#7).

Size reduction (each step measured; E2E must pass before commit). Target: ≤ 100 MB
(−25 %); Qt, Python, OCRmyPDF and Tesseract themselves are the irreducible core.
25. Build environment with runtime dependencies + PyInstaller only (no dev group).
26. Strip native libraries; exclude unused optional modules (Pillow AVIF, unused Qt
    image formats / plugins) — only where tests prove the feature is unaffected.
27. Bundle a Tesseract built from source without libarchive/curl/training tools
    (drops libarchive, libxml2, ICU 70 …); inventory lists it as a source-built component.
    Risk: Tesseract 4.1.1 → 5.x changes recognition slightly; the word checks on the
    real-life corpus guard it. Cost: a few minutes more for an uncached builder image.
28. Optional if still needed: a Qt ICU 73 data library trimmed to the locales the UI uses.
29. Size budget gate (`scripts/check_binary_size.py`) in the pipeline so it cannot regress;
    record before/after in `docs/benchmarks.md`.

**M2b result (0.17.3):** steps 21–29 done. 133.6 MB → **90.8 MB (−32 %)**, unpacked
326 → 210 MB, same functionality (all packaged E2E green after every step; GUI also
checked on a real Wayland session). Real-life corpus of 6 documents (1929–1967, EN/DE,
PD + CC BY-SA), 8 scanner-defect variants, 8 packaged + 4 Docker-image E2E tests. Found and
fixed on the way: invalid desktop entry (`Version=1.5`, two main categories).

30. ✅ **Protected PDFs (#12, owner chose both a and b, ADR 0011):** (a) open-password
    PDFs: password dialog / hidden terminal prompt / `--password-file`, copy protected
    with the same password and permissions; (b) owner-restricted PDFs: opt-in setting
    `process_restricted_pdfs` / `--process-restricted`, copy keeps the restrictions.
    Decrypted data only in a private temp folder; signed PDFs stay rejected.
31. ✅ **Recognition quality gate (requested 2026-11-10):** full ground truth instead of
    keywords — synthetic English/German pages (DejaVu fonts with ä ö ü ß, 3 resolutions,
    4 scanner defects) and the real 1950 page vs. its published text layer; on the dev
    setup, the packaged executable and the Docker image. Found and fixed: `eng+deu`
    dropped umlauts (92.7 % → 100 % German words) — the engine now passes English last.
    Results: [`docs/benchmarks.md`](benchmarks.md#recognition-quality-plan-step-31).
32. ✅ **Public release with Linux, Windows and macOS (requested 2026-11-10):** native
    Windows/macOS builds with smoke tests (`native.yml`), release workflow publishes a
    public release with all three platforms and verifies the published assets.
    First public release: [v0.19.1](https://github.com/marcelpetrick/SearchifyMyPDF/releases/tag/v0.19.1)
    (Linux 90.8 MB, Windows 154.2 MB, macOS arm64 73.1 MB; rehearsed as a draft first).
33. ✅ **Opt-in user-profile settings (#9, requested 2026-11-10, ADR 0012):** portable by
    default; when the app folder is read-only the user may explicitly move the settings
    to the profile folder (GUI button with confirmation, `--store-settings-in-profile`);
    a settings file beside the app always wins. Unit, UI and packaged E2E tests.
34. ✅ **Existing-text quality cross-check (#6, requested 2026-11-10, ADR 0013):** "Ask me"
    compares up to 3 text pages with a fresh recognition and shows the agreement
    (good ≥ 85 %, poor < 50 %) in the prompt; kept doubtful/poor text gets a note;
    `--check-text` reports per PDF without writing. Real-OCR integration tests.
35. ✅ **User-triggered update check (#2 stage 1, requested 2026-11-10, ADR 0014):**
    *Check for updates* (About) / `--check-update` asks GitHub's latest-release API once,
    over TLS with the OS certificate store (`truststore`), and offers the release page;
    nothing is downloaded or replaced. Stage 2 (verified download + swap + restart)
    waits for signing (#12).
36. ✅ **Background drop launch (owner request 2026-11-11, ADR 0015):** a drop on the
    launcher/executable processes without opening the window; only required questions
    and, if something needs attention, one message (show details / quit). Opt-in
    *Show this window when PDFs or folders are dropped*. Light theme reworked (neutral
    surfaces, gridless table, aligned settings). UI tests + real-X11 packaged E2E.

### M3 / M4 — Windows, macOS
Preview executables are built and smoke-tested on GitHub's Windows and macOS runners
(`scripts/build_native_binary.sh`, `native.yml`) and attached to every release. The Windows
executable bundles only the DLLs `tesseract.exe` imports, once (99.6 MB, was 154.2 MB).

- ✅ The unit, UI and real-OCR tests run on both platforms, on macOS for Apple silicon and Intel.
- ✅ Automated on the built files: Windows shell launch with dropped files and shortcuts, Ctrl+C
  and Ctrl+Break in the console, Finder open events and a macOS application bundle
  (`tests/native`).
- ✅ The parsers are sandboxed on both; the packaged Windows app uses an AppContainer (ADR 0016).
- ⏳ By hand, on real desktops: dragging with the mouse, SmartScreen and Gatekeeper wording,
  Windows 10 and 11, Windows Search (`docs/manual-test-script.md`, #7, #10, #11).
- ⏳ Signing and notarization need the owner's certificates (#12, `docs/owner-decisions.md`).

### Backlog that was deferred until 2026-12
- ✅ **Self-update (#2, ADR 0019):** built and tested, switched off until the owner creates the
  signing key (`docs/release-signing.md`).
- ✅ **Language packs (#3, ADR 0018):** 32 additional languages.
- ✅ **Page language detection (#4, ADR 0021):** optional report per page, off by default;
  recognition does not change.
- ✅ **Additional OCR engines (#5, ADR 0020):** the engine can be replaced; RapidOCR was measured
  and not added.
- 🟡 **Desktop testing (#7):** script and report form are ready, testers are needed.
- ✅ **Monetization (#8):** options in `docs/monetization-options.md`; the owner decides.
- 🟡 **Sandbox (#13, ADRs 0016–0017):** done on all platforms; not yet tried on Windows 10/11.

## Status

Architecture: [`docs/architecture.md`](architecture.md) (C4 context/container/component,
flowcharts, sequence diagrams and the GitHub Actions pipeline in Mermaid) and
[`docs/adr/`](adr/). Working rules: [`AGENTS.md`](../AGENTS.md).

Milestones: **M0 ✅ · M1 ✅ · M2 ✅ ·
M2b ✅ (steps 21–31) · M3 🟡 Windows preview #10 · M4 🟡 macOS preview #11.** The deferred
backlog is listed above; owner decisions are in #12.

| ID | Status | Evidence |
| --- | --- | --- |
| A01 | ✅ | `tests/integration/test_real_corpus.py` (real PD/CC scans 1929–1967, EN/DE), `test_engine_ocr.py` (synthetic EN/DE, 8 scanner defects), packaged + Docker-image E2E on the real corpus |
| A02 | ✅ | checksums before/after in workflow, fault (kill, cancel, overwrite failure) and E2E tests |
| A03 | ✅ | `test_folder_recursive_adjacent_and_repeat_run`, `test_nested_unicode_folder_real_ocr`, E2E offline conversion |
| A04 | ✅ | repeat-run, suffix-change and explicit-override tests (`test_workflow.py`, `test_inspect_discovery.py`) |
| A05 | ✅ | keep/ask/replace with digital and mixed fixtures; redo never force-rasterizes (`test_redo_replaces_previous_ocr_without_rasterizing`) |
| A06 | ✅ | overwrite/ask/skip incl. failed replacement keeps previous copy; CLI exit code 3 |
| A07 | ✅ | UI save/close/discard/cancel, write failure, read-only, malformed, stale settings tests |
| A08 | ✅ | packaged E2E: settings beside the executable, read-only app folder, no other writes |
| A09 | 🟡 | packaged E2E: installed launcher validated and started via `gio launch` with dropped files on a real X server, window mapped, files converted; GUI smoke on a real Wayland session; physical drag in GNOME/KDE: manual check pending (#7) |
| A10 | ✅ | packaged E2E in clean, offline Ubuntu 22.04 containers without Python/Tesseract |
| A11 | 🟡 | light/dark + EN/DE tested offscreen, screenshots in README; formal accessibility review pending (#7) |
| A12 | ✅ | worker-limit test (max concurrency), cancellation kills process tree, timeout test, benchmark |
| A13 | ✅ | off by default, true medians, no double counting, failure handling (`test_statistics.py`) |
| A14 | ✅ | locks, simultaneous instances, no-clobber, disk full, permission, alias, hard-kill recovery |
| A15 | ✅ | 99 % minimum for statement and branch coverage, enforced separately by the pipeline |
| A16 | ✅ | mutation 100 % of non-equivalent (min 95 %), real-OCR integration, packaged E2E |
| A17 | ✅ | `docs/desktop-matrix.md` records Linux x86-64 support and Windows x86-64 / macOS arm64 preview evidence |
| A18 | ✅ | release workflow publishes a public release with the tested Linux executable plus smoke-tested Windows/macOS previews, SHA256SUMS and inventories, then downloads and verifies the published assets (owner asked for public releases on 2026-11-10) |
| A19 | ⏳ | Windows preview is available; the manual indexing check in `docs/windows-search.md` is pending under M3 (#10) |
| A20 | ✅ | `docs/security-review.md` with regression tests; residual risk #13 |

## Progress log (one row per commit, appended by `scripts/commit.sh`)

| Version | Date | Step |
| --- | --- | --- |
| 0.1.0 | 2026-11-09 | chore: scaffold project with GPLv3, tooling and local pipeline |
| 0.1.1 | 2026-11-09 | ci: run localPipeline.sh in GitHub Actions on Python 3.12 and 3.13 |
| 0.1.2 | 2026-11-09 | chore: log every commit step in PLAN.md via commit helper |
| 0.2.0 | 2026-11-09 | feat(domain): add validated settings, policies, path rules and job outcomes |
| 0.3.0 | 2026-11-09 | feat(storage): add portable settings repository, atomic writes and stale-safe locks |
| 0.4.0 | 2026-11-09 | feat(discovery): add PDF inspection and recursive discovery with generated-copy exclusion |
| 0.5.0 | 2026-11-09 | feat(engine): add OCRmyPDF adapter running isolated, cancellable worker processes |
| 0.6.0 | 2026-11-09 | feat(publisher): add validated staging publication and shared CPU budget scheduler |
| 0.7.0 | 2026-11-09 | feat(workflow): add batch workflow with policy decisions, prompts, locking and cancellation |
| 0.8.0 | 2026-11-09 | feat(i18n): add English and German catalogs for outcomes, reasons, UI and prompts |
| 0.9.0 | 2026-11-09 | feat(statistics): add opt-in local statistics with true medians and labelled estimates |
| 0.10.0 | 2026-11-09 | feat(platform): add bundled runtime setup, Linux launcher integration and component inventory |
| 0.11.0 | 2026-11-09 | feat(ui): add Qt desktop UI with drop zone, progress, prompts, settings, statistics and about |
| 0.12.0 | 2026-11-09 | feat(cli): add entry point with drop-launch dispatch, headless CLI and exit codes |
| 0.12.1 | 2026-11-09 | fix(engine): run OCRmyPDF page workers as threads for frozen-app safety |
| 0.13.0 | 2026-11-10 | build(linux): add self-contained PyInstaller executable with bundled Tesseract and packaged E2E tests |
| 0.14.0 | 2026-11-10 | ci(release): add tag-triggered release pipeline promoting tested assets to a draft release |
| 0.15.0 | 2026-11-10 | build(docker): add headless CLI image with smoke test and GHCR publishing workflow |
| 0.16.0 | 2026-11-10 | test(mutation): add mutmut baseline, hardening tests, threshold and scheduled workflow |
| 0.16.1 | 2026-11-10 | fix(publisher): remove staging leftovers of interrupted runs and add fault tests |
| 0.16.2 | 2026-11-10 | fix(ui): improve progress bar contrast and escape ampersand in group titles |
| 0.16.3 | 2026-11-10 | fix(inventory): list only bundled runtime components and the PyInstaller bootloader |
| 0.16.4 | 2026-11-10 | docs(architecture): add C4 views, flow diagrams, pipeline overview and ADRs 0001-0009 |
| 0.16.5 | 2026-11-10 | docs: add security review, compliance checklist, desktop matrix, Windows Search guide and benchmark baseline |
| 0.16.6 | 2026-11-10 | ci(deps): add Dependabot and daily pip-audit dependency scan |
| 0.16.7 | 2026-11-10 | docs(readme): document usage, pipeline, Docker and add real UI screenshots |
| 0.16.8 | 2026-11-10 | chore(scripts): add sample corpus generator and run mutation checks on core PRs |
| 0.16.9 | 2026-11-10 | docs(plan): record milestone status and evidence for A01-A20 |
| 0.16.10 | 2026-11-10 | fix(ui): keep paths added during a run queued and start open events afterwards |
| 0.16.11 | 2026-11-10 | fix(ui): record statistics according to the batch settings snapshot |
| 0.16.12 | 2026-11-10 | fix(cli): cancel headless runs cleanly on SIGINT and SIGTERM |
| 0.16.13 | 2026-11-10 | fix(storage): never break a live same-host lock and age out foreign locks after the max timeout |
| 0.16.14 | 2026-11-10 | test(storage): cover staging leftovers that cannot be deleted |
| 0.16.15 | 2026-11-10 | docs(plan): plan more E2E coverage, real-life fixtures and a smaller executable |
| 0.16.16 | 2026-11-10 | test(fixtures): add real-life public-domain and CC BY-SA scan corpus with workflow tests |
| 0.16.17 | 2026-11-10 | test(fixtures): generate scanner-defect, long and owner-restricted synthetic PDFs with OCR tests |
| 0.16.18 | 2026-11-10 | test(e2e): packaged binary converts the real-life corpus, cancels on docker stop and prompts on a terminal |
| 0.16.19 | 2026-11-10 | test(e2e): run real-life corpus, /config settings, docker stop and non-root checks against the Docker image |
| 0.16.20 | 2026-11-10 | fix(desktop): write a launcher that desktop-file-validate accepts and lists once in menus |
| 0.16.21 | 2026-11-10 | test(e2e): launch the installed desktop entry with dropped files on a real X server |
| 0.16.22 | 2026-11-10 | build(linux): bundle only runtime dependencies and PyInstaller into the executable |
| 0.17.0 | 2026-11-10 | build(linux): bundle Tesseract 5.5.3 built from source without libarchive, ICU 70 and OpenMP |
| 0.17.1 | 2026-11-10 | build(linux): strip native libraries and drop unused codecs and Qt plugins |
| 0.17.2 | 2026-11-10 | build(linux): bundle Qt's ICU 73.2 data trimmed to the English/German UI |
| 0.17.3 | 2026-11-10 | ci(size): fail the pipeline above a 95 MB executable budget and document the size reduction |
| 0.17.4 | 2026-11-10 | docs(plan): record M2b results and the protected-PDF decision |
| 0.17.5 | 2026-11-10 | ci(docker): install Qt runtime libraries before running the image E2E tests |
| 0.17.6 | 2026-11-10 | build(linux): retry flaky mirror downloads when building the builder image |
| 0.17.7 | 2026-11-10 | ci(native): build and smoke-test Windows and macOS executables on GitHub runners |
| 0.17.8 | 2026-11-10 | ci(native): build the macOS executable on the macos-15 runner (macos-14 was retired) |
| 0.18.0 | 2026-11-10 | feat(protection): process password-protected and opt-in owner-restricted PDFs, copies stay protected |
| 0.18.1 | 2026-11-10 | fix(ocr): keep German umlauts by passing English last, gated by a ground-truth quality test |
| 0.19.0 | 2026-11-10 | ci(release): publish public releases with Linux, Windows and macOS executables and verify the published assets |
| 0.19.1 | 2026-11-10 | ci(release): verify drafts in the publish job and public releases with a read-only token |
| 0.19.2 | 2026-11-10 | docs(plan): record the first public release v0.19.1 with all three platforms |
| 0.19.3 | 2026-11-10 | build(deps): uv 0.13.7, Tesseract 5.5.4 (Linux), pinned Chocolatey Tesseract 5.5.3, markdown-it-py 4.3.0, mdit-py-plugins 0.7.0, pyinstaller-hooks-contrib 2026.10 |
| 0.20.0 | 2026-11-10 | feat(settings): opt-in user-profile settings when the app folder is read-only, portable stays the default (#9) |
| 0.21.0 | 2026-11-10 | feat(ocr): cross-check existing text against a fresh recognition before asking, and --check-text review (#6) |
| 0.21.1 | 2026-11-10 | ci(native): smoke-test the existing-text cross-check and the profile settings opt-in on Windows and macOS |
| 0.21.2 | 2026-11-10 | docs(release): mention the opt-in profile settings in the release notes |
| 0.21.3 | 2026-11-10 | docs(readme): release badge tracks tag pushes only, coverage badge shows the measured 99.8 % / 99.4 % |
| 0.22.0 | 2026-11-10 | feat(update): user-triggered update check against the latest GitHub release, offers the download page (#2 stage 1) |
| 0.22.1 | 2026-11-11 | build(windows): bundle only the DLLs tesseract.exe imports, once (154.2 MB to 99.6 MB) |
| 0.22.2 | 2026-11-11 | style(ui): calmer light theme (neutral surfaces), gridless results table, aligned settings labels, consistent fields |
| 0.23.0 | 2026-11-11 | feat(ui): dropped files are processed in the background without the window; opt-in setting shows it |
| 0.23.1 | 2026-11-11 | fix(windows): serialize pikepdf access so protected PDFs convert in parallel batches; unit and UI tests now run on the Windows and macOS runners |
| 0.23.2 | 2026-11-11 | test(mutation): kill the five survivors of the first GitHub mutation run, record the 2026-11-11 baseline |
| 0.23.3 | 2026-11-11 | fix(cli): on Windows, input from NUL (scheduled tasks, < NUL) is not a terminal, so Ask policies exit 3 instead of cancelling |
| 0.23.4 | 2026-11-12 | ci(native): run the real-OCR integration tests on the Windows and macOS runners; make the hard-kill and drop-launch tests portable |
| 0.24.0 | 2026-11-12 | feat(security): sandbox the OCR worker on Linux with Landlock and seccomp (writes only to its temp folder and the copy, no network) (#13) |
| 0.24.1 | 2026-11-12 | test(sandbox): run the fake-libc Landlock tests only on Linux hosts (O_PATH is Linux-only) |
| 0.25.0 | 2026-11-13 | feat(security): the Linux OCR worker may read only the runtime and its source document, no other user files (#13) |
| 0.26.0 | 2026-11-13 | feat(security): parse every PDF in a sandboxed PDF service process, never in the application (#13) |
| 0.27.0 | 2026-11-13 | feat(security): sandbox the OCR worker and the PDF service on macOS (Seatbelt) and Windows (Low integrity); the worker writes its output through a handle opened before the sandbox (#13) |
| 0.27.1 | 2026-11-13 | build(deps): pikepdf 10.18.1, coverage 7.17.3, ruff 0.17.5, types-psutil 7.2.2.20261111, uv 0.13.8 |
| 0.27.2 | 2026-11-13 | fix(security): the packaged app no longer grants reads to the folder it was saved in, and a hung PDF service is always reported as a timeout (#13) |
| 0.27.3 | 2026-11-27 | build(deps): refresh Python pins, the lockfile, uv and the bundled Linux Tesseract; correct release and security documentation |
| 0.27.4 | 2026-12-24 | fix(engine): never signal a process group for pid 1 or lower, and fail tests that try |
| 0.27.5 | 2026-12-24 | ci(mutation): run on every push to main; local runs are isolated in their own process namespace or refused |
| 0.27.6 | 2026-12-24 | ci(coverage): require 99 % statement and 99 % branch coverage |
| 0.27.7 | 2026-12-24 | build(deps): OCRmyPDF 17.16.0, pikepdf 10.19.0, PySide6 6.12.1, pypdfium2 5.16.0 and refreshed tooling |
| 0.27.8 | 2026-12-24 | build(deps): uv 0.14.0 and setup-uv v10.4.2 |
| 0.27.9 | 2026-12-24 | build(deps): bundle Tesseract 5.5.6 in the Linux executable |
| 0.27.10 | 2026-12-24 | fix(security): make PIL.ImageMath unimportable in the processes that parse documents (CVE-2026-137940) |
| 0.28.0 | 2026-12-24 | feat(update): signed self-update with verification, restart and rollback; inactive until a public key is built in (#2) |
| 0.28.1 | 2026-12-24 | ci: keep retrying the pinned language data for up to five minutes when GitHub answers with errors |
| 0.28.2 | 2026-12-24 | build(linux): no PyInstaller warnings about modules the executable leaves out |
| 0.28.3 | 2026-12-24 | fix(windows): cancel cleanly on Ctrl+C and Ctrl+Break in a console (#10) |
| 0.29.0 | 2026-12-24 | feat(macos): files opened from Finder are processed in the background as one batch (#11) |
| 0.30.0 | 2026-12-24 | build(macos): application bundle beside the plain executable, optional signing and an Intel build (#11) |
| 0.30.1 | 2026-12-24 | ci(native): test the built files through console, Windows shell and Finder events (#10, #11) |
| 0.30.2 | 2026-12-24 | docs(testing): manual test script, report form and a clearer desktop matrix (#7) |
| 0.30.3 | 2026-12-24 | docs: owner decision paper and monetization options note (#12, #8) |
| 0.31.0 | 2026-12-24 | feat(languages): install, verify and use 32 additional OCR languages from Settings, the command line or a local file (#3) |
| 0.31.1 | 2026-12-24 | docs: move the plan, the specification, the contributing guide and the security policy to docs/ |
| 0.31.2 | 2026-12-24 | ci: README badges show the line coverage, branch coverage and mutation score measured on main |
| 0.31.3 | 2026-12-24 | test: cover the error details, read limit and leftover handling of the language pack store |
| 0.31.4 | 2026-12-24 | test: cover the read limit of an empty language catalogue and record the mutation results |
| 0.31.5 | 2026-12-25 | test: the running-copies test no longer copies protected file flags on macOS |
| 0.31.6 | 2026-12-25 | refactor(engine): one place names the OCR engine, another recognizer can use the sandboxed worker, and engines can be compared offline (#5) |
| 0.31.7 | 2026-12-25 | test: parser processes started by the import-guard tests get a private temporary folder |
| 0.31.8 | 2026-12-25 | test: the test-only engine states its built-in languages |
| 0.31.9 | 2026-12-25 | docs(engine): RapidOCR is measured against Tesseract and not added (ADR 0020, #5) |
| 0.32.0 | 2026-12-25 | feat(security): on Windows the packaged app parses PDFs in an AppContainer that also blocks reading other files and the network (ADR 0016, #13) |
| 0.32.1 | 2026-12-25 | test(native): the macOS application is opened without the test suite's settings folder and language data (#11) |
| 0.32.2 | 2026-12-25 | docs(plan): status of Windows, macOS and the former backlog |
| 0.32.3 | 2026-12-25 | docs(security): the owner accepts the unreachable Pillow flaw for the next release (CVE-2026-137940) |
| 0.33.0 | 2026-12-25 | feat(languages): report in which language each page is written, on request and without changing recognition (ADR 0021, #4) |
| 0.33.1 | 2026-12-25 | build(deps): update hypothesis to 6.179.0 and rpds-py to 2026.12.2 |
| 0.33.2 | 2026-12-25 | fix(updater): a second attempt no longer overwrites the kept working version while an update is unconfirmed |
| 0.33.3 | 2026-12-25 | fix(updater): hidden processes of other users no longer lock the window during an update |
| 0.33.4 | 2026-12-25 | fix(updater): keep the previous version by copying on macOS volumes without hard links |
| 0.33.5 | 2026-12-25 | fix(languages): report a lost connection as a failed download, not as a wrong checksum |
| 0.33.6 | 2026-12-25 | fix(languages): a damaged pack no longer holds back the others when the settings move |
| 0.33.7 | 2026-12-25 | fix(windows): a failed container launch leaves no grant on the work folder that the Low integrity child uses next (ADR 0016, #13) |
| 0.33.8 | 2026-12-25 | fix(security): a too deeply nested answer of the PDF service fails the document instead of escaping as RecursionError (ADR 0017) |
| 0.33.9 | 2026-12-25 | fix(windows): the log no longer claims Low integrity when the sandbox is switched off |
| 0.33.10 | 2026-12-25 | fix(text-check): read Tesseract's output as UTF-8, not in the Windows code page |
| 0.33.11 | 2026-12-25 | fix(statistics): treat infinite and oversized numbers as a damaged file |
| 0.33.12 | 2026-12-25 | fix(languages): keep the private copy of the Tesseract configuration removable |
| 0.33.13 | 2026-12-25 | fix(sandbox): a link on PATH that points to itself no longer stops every document |
| 0.33.14 | 2026-12-25 | fix(updater): Intel Macs find their own build in a release |
| 0.33.15 | 2026-12-25 | docs(languages): packs with a system Tesseract 4 need TESSDATA_PREFIX (ADR 0018) |
| 0.33.16 | 2026-12-25 | fix(ui): mark a selected language as not installed right after it was removed |
| 0.33.17 | 2026-12-25 | fix(ui): do not quit a background drop launch while further dropped files are being processed |
| 0.33.18 | 2026-12-25 | fix(ui): closing the window no longer crashes when the batch ends while the question is open |
| 0.33.19 | 2026-12-25 | docs(owner): the release notes must change once the builds are signed (#12) |
| 0.33.20 | 2026-12-25 | fix(sandbox): a broken PATH entry no longer opens the folder that holds it to the parsers |
| 0.33.21 | 2026-12-25 | ci(mutation): show why mutmut failed instead of discarding its output |
| 0.33.22 | 2026-12-25 | fix(windows): waiting for a contained process no longer keeps another thread from ending it (#13) |
| 0.33.23 | 2026-12-26 | docs: correct statements that no longer match the program and its tests |
| 0.33.24 | 2026-12-26 | ci: run the tests in parallel and package beside them |
| 0.33.25 | 2026-12-26 | ci(macos): keep the packages compiled for Intel between runs |
