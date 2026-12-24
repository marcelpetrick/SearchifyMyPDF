# 0002 — PyInstaller one-file executable built on Ubuntu 22.04

- Status: accepted
- Date: 2026-11-09

## Context
Users must not install Python or Tesseract (VISION §10). Linux first: "AppImage or a
validated equivalent". Settings must live beside the real application file.

## Decision
- **PyInstaller 6** in `--onefile` mode, spec in `packaging/linux/searchify-pdf.spec`.
- Built inside `packaging/linux/Dockerfile.build` (**Ubuntu 22.04**, glibc 2.35 baseline).
- Bundles `tesseract` (5.5.6, built from the pinned upstream source without libarchive/curl/OpenMP — see `packaging/linux/Dockerfile.build`; 4.1.1 from Ubuntu until 0.16.22) into `bin/`, its shared libraries, the pinned
  `tessdata_fast` eng/deu/osd data, the component inventory and license texts.
- At startup the frozen app prepends `<bundle>/bin` to `PATH` and sets
  `TESSDATA_PREFIX`; system helpers get the original `LD_LIBRARY_PATH` back.
- `sys.executable` of a one-file app is the file the user launched, so the settings
  file lands beside it — never in the temporary extraction directory.

## Validation
`scripts/e2e_packaged.sh` runs the artifact in clean, offline Ubuntu 22.04 containers
without Python/Tesseract (CLI, portable settings, read-only app folder, GUI offscreen).

## Consequences
One file per OS/architecture. macOS additionally gets the same application as a one-folder
`.app` bundle (PyInstaller deprecates one-file bundles), packed with `ditto` as
`<executable name>.app.zip` so that symbolic links and signatures survive the download. The
plain executable stays: the command line and the updater use it. AppImage desktop integration is replaced by an explicit
`--install-desktop-entry` launcher (ADR 0005). Start-up extracts to a temp dir (~1 s).
