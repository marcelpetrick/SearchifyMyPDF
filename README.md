# Searchify PDF

[![Local Pipeline](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/ci.yml)
[![Native builds](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/native.yml/badge.svg?branch=main)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/native.yml)
[![Docker](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/docker.yml/badge.svg?branch=main)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/docker.yml)
[![Dependencies](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/dependencies.yml/badge.svg?branch=main)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/dependencies.yml)
[![Release](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/release.yml/badge.svg?event=push)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/release.yml)
[![Latest Release](https://img.shields.io/github/v/release/marcelpetrick/SearchifyMyPDF?sort=semver)](https://github.com/marcelpetrick/SearchifyMyPDF/releases/latest)
[![License: GPL v3 or later](https://img.shields.io/badge/license-GPLv3%20or%20later-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab.svg)](https://www.python.org/)
[![PySide6 6.12.1](https://img.shields.io/badge/PySide6-6.12.1-41cd52.svg)](https://doc.qt.io/qtforpython-6/)
[![OCRmyPDF 17.16.0](https://img.shields.io/badge/OCRmyPDF-17.16.0-orange.svg)](https://ocrmypdf.readthedocs.io/)
[![Line coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fmarcelpetrick%2FSearchifyMyPDF%2Fbadges%2Fline-coverage.json)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/ci.yml?query=branch%3Amain)
[![Branch coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fmarcelpetrick%2FSearchifyMyPDF%2Fbadges%2Fbranch-coverage.json)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/ci.yml?query=branch%3Amain)
[![Mutation score](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fmarcelpetrick%2FSearchifyMyPDF%2Fbadges%2Fmutation-score.json)](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/mutation.yml?query=branch%3Amain)

**Make scanned PDFs searchable.** Drop a PDF or a whole folder onto Searchify PDF and it
writes a searchable copy right next to each original — `Contracts/2025/Acme.pdf` becomes
`Contracts/2025/Acme_searchable.pdf`. Text recognition runs **locally** (OCRmyPDF +
Tesseract, English and German bundled, more languages on request); documents are never
uploaded, originals are never modified, and no Python or OCR installation is needed.

**Author: Marcel Petrick <mail@marcelpetrick.it>**

**License: GPLv3 or later. See [`LICENSE`](LICENSE).**

**Note: project is generated with AI.**

![Searchify PDF after converting a folder (light theme)](docs/media/screenshot-convert-light.png)

<details>
<summary>Dark theme and German settings</summary>

![Dark theme](docs/media/screenshot-convert-dark.png)
![Einstellungen auf Deutsch](docs/media/screenshot-settings-de.png)

</details>

## Features

- **Drop and done:** drop PDFs/folders on the installed launcher (or the executable) and they
  are processed **in the background** with your saved settings: no window, only questions
  your settings ask for (password, overwrite), and a message only if something needs
  attention. Enable *Show this window when PDFs or folders are dropped* to watch progress;
  double-click opens the window, which also accepts drops. Folders include all subfolders.
- **Copies beside originals** with a configurable suffix (default `_searchable`); no extra
  output folders; originals are only read. Generated copies are recognised and never
  re-processed (`_searchable_searchable.pdf` cannot happen).
- **Existing text:** keep it and only OCR image-only pages (default), always replace old
  OCR (`--on-existing-text replace`, never rasterizing), or ask — the question shows how well the old
  text agrees with a fresh recognition of up to 3 pages (good / doubtful / poor), and
  `--check-text` reports that for a whole folder without writing anything.
- **Existing copy:** overwrite, skip, or ask (default) — with "apply to the rest of this batch".
- **Protected PDFs:** asks for the password (or reads `--password-file`) and protects the
  copy with the same password and permissions; PDFs with usage restrictions ("no copying")
  are processed only when enabled in Settings, and the copy keeps the restrictions.
  Signed PDFs are rejected. See [`docs/adr/0011-protected-pdfs.md`](docs/adr/0011-protected-pdfs.md).
- **Safe publishing:** staged in the target folder, validated, then atomically published;
  failures, cancellation, full disks or crashes never damage the previous copy.
- **Sandboxed parsing:** a separate PDF service receives document bytes from the app
  for inspection, validation and re-encryption. The OCR worker writes the copy through
  a pre-opened file handle. Both processes restrict file and network access on Linux
  and macOS where the sandbox is available. On Windows, the one-file app
  uses an AppContainer that restricts all three; if its self-test fails, and by default
  when running from source, Low integrity restricts writes only. `--sandbox-status` shows
  what is active; `SEARCHIFY_PDF_LOG=info` logs it for every converted document.
  See [ADR 0016](docs/adr/0016-worker-sandbox.md) and [ADR 0017](docs/adr/0017-pdf-service.md).
- **Parallel but bounded:** Automatic, one-after-another, or a fixed number of documents;
  one shared CPU budget; cancel kills OCR processes cleanly.
- **Portable settings** in `searchify-pdf.settings.json` next to the app; Save / Discard /
  Cancel on close; clear guidance when the folder is read-only, and an explicit opt-in to
  keep them in your user profile instead (*Store settings in my user profile*, or
  `--store-settings-in-profile`).
- **Light/dark themes, English/German UI**, keyboard shortcuts (Ctrl+O, Ctrl+Shift+O,
  Ctrl+Enter, Esc, Ctrl+S), status text never relies on colour alone.
- **32 more document languages** on request: *Settings → More languages…* downloads a
  language or installs it from a file, see [Document languages](#document-languages).
- **Page languages** (off by default): reports in which language each recognised page seems
  to be written, see [Page languages](#page-languages).
- **Optional local statistics** (off by default): counts, configured languages, detected
  page languages (counted separately), true medians; per-page time is shown as a
  labelled estimate.
- **About & licenses** offline, generated from the real build inputs.
- **Check for updates** only when you click it (About tab, or `--check-update`): one HTTPS
  request to GitHub's public release API, and if a newer version exists, the download page
  opens in your browser. Nothing is downloaded or installed automatically
  ([ADR 0014](docs/adr/0014-user-triggered-update-check.md)).
- **Self-update, prepared but not active yet:** once the project's public signing key is
  built in, the packaged executables can, after you confirm, download the new version,
  check its signature and checksum, replace themselves and restart; if the new version does
  not start, the previous one is put back ([ADR 0019](docs/adr/0019-self-update.md)). Until
  then, *Check for updates* opens the download page. Docker and Python installations are
  updated the way they were installed.

## Install and use

Every [release](https://github.com/marcelpetrick/SearchifyMyPDF/releases) has executables
for 🐧 Linux x86-64, 🪟 Windows x86-64 and 🍎 macOS (Apple silicon, and Intel when that build succeeded), plus `SHA256SUMS`.
Linux runs the full packaged end-to-end suite. Windows and macOS builds are
**previews**. Their native runners run unit, UI and OCR integration tests and
smoke-test the executable (version, licenses, GUI drop, OCR with bundled Tesseract).
Neither preview build carries a publisher signature.

### Linux

1. Download the Linux executable and `SHA256SUMS` from the same
   [release](https://github.com/marcelpetrick/SearchifyMyPDF/releases).
   Verify the executable with `sha256sum -c SHA256SUMS --ignore-missing`.
   If you use the `searchify-pdf-linux-x86_64` artifact from a
   [Local Pipeline run](https://github.com/marcelpetrick/SearchifyMyPDF/actions/workflows/ci.yml),
   extract the archive and verify the executable with its included
   `.sha256` file using `sha256sum -c searchify-pdf-*-linux-x86_64.sha256`.
2. Put it into a folder you can write to (settings are stored beside it), then:

```bash
chmod +x searchify-pdf-*-linux-x86_64
./searchify-pdf-*-linux-x86_64                          # open the window
./searchify-pdf-*-linux-x86_64 --install-desktop-entry  # app-menu launcher: drop PDFs/folders on it
./searchify-pdf-*-linux-x86_64 ~/Scans                  # process using the saved drop settings
```

Requirements: x86-64 Linux with glibc ≥ 2.35 (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch/Manjaro)
and a normal desktop (X11 or Wayland).

### Windows and macOS (preview)

- **Windows 10/11:** run `searchify-pdf-<version>-windows-x86_64.exe`. It is not signed yet, so
  SmartScreen may warn: *More info → Run anyway*. A console window opens next to the app.
- **macOS 15+:** unzip `searchify-pdf-<version>-macos-arm64.app.zip` (Intel: `-macos-x86_64.app.zip`)
  and move *Searchify PDF* into a folder you can write to; the settings are stored beside it. It is
  not notarized yet: after the blocked first start, allow it under *System Settings → Privacy &
  Security → Open Anyway*. Drop PDFs or folders on its icon in Finder or the Dock.
  The plain executable without `.app.zip` is for the command line:
  `xattr -d com.apple.quarantine searchify-pdf-<version>-macos-arm64 && chmod +x searchify-pdf-<version>-macos-arm64 && ./searchify-pdf-<version>-macos-arm64`.
- Both accept the same command-line options as Linux (`--cli`, `--password-file`, …).

### Command line

```bash
searchify-pdf --cli ~/Scans                                  # headless, prompts on a terminal
searchify-pdf --cli --non-interactive --on-existing-output skip ~/Scans
searchify-pdf --cli --on-existing-text replace --languages eng --jobs 4 report.pdf
searchify-pdf --cli --password-file passwords.txt --process-restricted ~/Statements
searchify-pdf --check-update                                 # is a newer release out?
searchify-pdf --update                                       # … and install it after a confirmation
searchify-pdf --licenses | --version | --help
```

Exit codes: `0` success · `1` failures or cancelled · `2` usage error · `3` a decision is
required ("Ask me" policy without a terminal — nothing was overwritten).

### Document languages

English and German are built in. Other languages are installed only when you ask for them:

- **Window:** *Settings → More languages…* lists the languages with their size and status.
  *Install* downloads the selected one, *Install from file…* takes a file you already have,
  *Remove* deletes it. Then tick the language in Settings.
- **Command line:**

```bash
searchify-pdf --list-languages                    # code, name, size, status
searchify-pdf --install-language fra+pol          # download
searchify-pdf --install-language-file fra.traineddata
searchify-pdf --remove-language pol
searchify-pdf --cli --languages fra+eng ~/Scans   # use it
```

- **Offline:** download `<code>.traineddata` from
  [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) on
  another computer and install it from the file. Other versions and unknown files are
  rejected.
- **Checked:** every file must match the size and SHA-256 built into the app, before it is
  stored and again each time it is used.
- **Where:** in `searchify-pdf.languages/` beside the settings file. In a read-only folder,
  the app says what to do.
- Select only the languages your documents contain. If a selected language is not
  installed, documents fail with a message that names it.
- **Quality:** nine languages in different scripts were tested on one clean page each.
  **Korean and Hindi are weak:** a third of the Korean text was lost, and a quarter of the
  Hindi words were damaged. The others have not been tested. See
  [`docs/benchmarks.md`](docs/benchmarks.md#other-scripts-adr-0018).

### Page languages

*Report the language of each page* in the settings, or `--detect-languages`, adds a line such
as `Page languages: German 12, English 3, uncertain 2` to every document and to the summary.

- Every page is judged on its own, from the words the recognition found on it. *Uncertain*
  is a normal answer: for invoices, forms, short or rotated pages, pages in two languages,
  and often for Danish and Norwegian. *Not measured* means the page kept its old text.
- It is **information only**. Recognition always uses all languages you selected.
- If pages look like a language that is not installed or not selected, a hint says so. A
  page in a script the selected languages can't read, such as Russian with German and
  English, stays *uncertain* without a hint.
- It can be wrong for a language it does not know that is close to one it does: Galician is
  reported as Portuguese, Afrikaans as Dutch.
- The optional statistics use a new file format for it. Existing statistics are kept and
  upgraded. A release from before this feature can't read the new format: if you go back to
  one, it starts with empty statistics and replaces the file.

Measurements are in [`docs/benchmarks.md`](docs/benchmarks.md#page-language-detection-adr-0021),
the reasons in [ADR 0021](docs/adr/0021-page-language-detection.md).

### Docker (headless CLI)

```bash
docker run --rm -v "$PWD:/data" ghcr.io/marcelpetrick/searchifymypdf:latest /data
docker run --rm -v "$PWD:/data" -v "$PWD/.searchify:/config" \
    ghcr.io/marcelpetrick/searchifymypdf:latest --on-existing-output overwrite /data
```

The image runs as an unprivileged user, needs no network during OCR, and reads optional
settings from `/config/searchify-pdf.settings.json`. A Compose service can use a
numeric release tag and run with networking disabled.

```yaml
services:
  searchify:
    image: ghcr.io/marcelpetrick/searchifymypdf:0.33.1
    network_mode: none
    volumes:
      - ./scans:/data
```

Run `docker compose run --rm searchify /data` from the directory with the Compose
file. The container user needs write access to `./scans` to save adjacent copies.

Language packs are kept in `/config` as well. Install them once with network access; the
container user (uid 1000) needs write access to the folder:

```bash
docker run --rm -v "$PWD/.searchify:/config" \
    ghcr.io/marcelpetrick/searchifymypdf:latest --install-language fra
```

### Making copies findable

Desktop search tools index the embedded text. On Windows, PDF content indexing must be
enabled — see [`docs/windows-search.md`](docs/windows-search.md).

## Development

```bash
uv sync --locked && scripts/fetch_tessdata.sh   # needs uv, tesseract-ocr, Docker for packaging
uv run searchify-pdf                            # run from source
./localPipeline.sh                              # the full gate (same as CI)
./localPipeline.sh --fast                       # quick loop: format, lint, types, unit tests
./localPipeline.sh --package-only               # only executable, packaged E2E and Docker
./localPipeline.sh --mutation                   # additionally mutation testing
scripts/commit.sh patch "fix(scope): message"   # bump version → gate → commit → push
```

### Pipeline

`./localPipeline.sh` is the single gate; GitHub Actions only prepare a runner and call it.

| Stage | What |
| --- | --- |
| sync / tessdata / languages | `uv sync --locked`; pinned, SHA-256-verified language data, and the packs for the OCR tests in other scripts |
| format / lint / types / headers | Black, Ruff, mypy `--strict`, SPDX GPL headers |
| tests | pytest in four parallel processes (`TEST_WORKERS`): unit + property tests, integration with **real OCR** (synthetic documents and a real-life corpus of public-domain / CC BY-SA scans 1929–1967, English and German — see `tests/fixtures/real/SOURCES.md`), a **recognition quality gate** against full ground truth (synthetic EN/DE incl. umlauts, real 1950 print; see [`docs/benchmarks.md`](docs/benchmarks.md#recognition-quality-plan-step-31)), UI tests offscreen (pytest-qt), fault/adversarial tests |
| coverage | statement **and** branch coverage checked separately, minimum 99 % |
| wheel | sdist + wheel |
| binary / size | PyInstaller one-file executable built in Ubuntu 22.04 with Tesseract built from source; size budget 95 MB. Measurements are in [`docs/benchmarks.md`](docs/benchmarks.md). |
| e2e | packaged executable in clean, **offline** containers without Python/Tesseract: CLI, real-life corpus, portable settings, read-only app folder, `docker stop` cancel, terminal prompts, GUI drop launch, desktop launcher on a real X server |
| docker | builds the CLI image and runs its E2E tests offline (real-life corpus, `/config`, `docker stop`, non-root) |
| mutation (opt-in, on every push to `main` and weekly in CI) | mutmut on the core, minimum 95 % — see [`docs/mutation-baseline.md`](docs/mutation-baseline.md) |

Workflows: **Local Pipeline** (push/PR, Python 3.12 full + 3.13), **Docker** (build, smoke,
publish to GHCR), **Native builds** (Windows + macOS executables, smoke-tested), **Release** (tag `v*` →
full Linux pipeline + native builds → public GitHub release with all three platforms,
`SHA256SUMS`, inventories → download and verify the published assets), **Mutation** (pushes to `main` and weekly), **Dependencies** (pip-audit daily).

### Documentation

- [`VISION.md`](docs/VISION.md) — product specification · [`PLAN.md`](docs/PLAN.md) — plan, status, per-commit log
- [`AGENTS.md`](AGENTS.md) — working rules · [`CONTRIBUTING.md`](docs/CONTRIBUTING.md) · [`SECURITY.md`](docs/SECURITY.md)
- [`docs/architecture.md`](docs/architecture.md) — C4 views, flows and pipeline (Mermaid)
- [`docs/adr/`](docs/adr/) — architecture decision records
- [`docs/security-review.md`](docs/security-review.md), [`docs/compliance.md`](docs/compliance.md),
  [`docs/desktop-matrix.md`](docs/desktop-matrix.md), [`docs/benchmarks.md`](docs/benchmarks.md)
- [`docs/manual-test-script.md`](docs/manual-test-script.md) — for testers without developer knowledge
- [`docs/owner-decisions.md`](docs/owner-decisions.md), [`docs/monetization-options.md`](docs/monetization-options.md) — open decisions
- [`scripts/README.md`](scripts/README.md) — every helper script

## Known limitations

- Windows and macOS preview builds carry no publisher signature. Dropping with the mouse in
  Explorer, Finder and the Linux docks still needs testers: see the
  [manual test script](docs/manual-test-script.md) and the [desktop matrix](docs/desktop-matrix.md).
- Digitally signed PDFs are rejected (reported, untouched); a copy would invalidate the signature.
- Desktop search tools may not index the text of password-protected copies.
- Pages that mix digital text with scanned regions keep their text unchanged in the default
  "keep existing text" mode.
- English and German language data are bundled, others must be installed. Korean and
  Hindi give poor results ([figures](docs/benchmarks.md#other-scripts-adr-0018)). Handwriting
  and very poor scans are not guaranteed to be recognised.
- Dropping onto the raw executable depends on the file manager — install the launcher.
