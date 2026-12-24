# 0005 — Drop integration on Linux

- Status: accepted
- Date: 2026-11-09

## Context
Dropping onto a raw ELF is not supported uniformly by Linux file managers (§10).

## Decision
- The app accepts paths as arguments; with paths it opens the window and starts at once
  with the saved settings (drop launch). Without paths it opens the window.
- `searchify-pdf --install-desktop-entry` (also a button in About) writes a freedesktop
  launcher with `Exec=… %F` and `MimeType=application/pdf;inode/directory;` and an icon.
  Docks/menus that honour it accept drops; it also adds "Open with".
- The window has its own drop zone; Add PDFs/Add folder are the universal fallback.
- macOS: the application bundle declares PDFs and folders as document types with the rank
  "Alternate" (never the default program). Finder's `QFileOpenEvent`s are queued and started;
  `tests/native/test_macos.py` delivers them with `open -a`.
- Windows: Explorer passes dropped files as arguments, also through a shortcut;
  `tests/native/test_windows.py` starts the executable and a `.lnk` that way.

## Consequences
Drop behaviour depends on the desktop; see `docs/desktop-matrix.md`.
