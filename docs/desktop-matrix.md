# Platform and desktop evidence matrix (A17)

Only rows with automated or recorded evidence are claimed as supported.

**Status:** ✅ automated — runs in CI · 🔶 automated, first run on the runner pending ·
👤 manual pending — needs a person with the
[manual test script](manual-test-script.md) (step in brackets) · ❌ not supported.

## Linux

| What | Evidence | Status |
| --- | --- | --- |
| x86-64, glibc ≥ 2.35: executable `searchify-pdf-<v>-linux-x86_64` | Packaged E2E in clean offline Ubuntu 22.04 (CLI, portable settings, read-only app folder, GUI offscreen drop launch) | ✅ |
| Ubuntu 24.04 (GitHub runner), source + wheel | CI pipeline incl. UI offscreen | ✅ |
| Manjaro (glibc 2.44), KDE | Developer machine: real OCR, UI, screenshots (recorded, not repeated in CI) | ✅ |
| Launcher started with files (`%F`) | Packaged E2E: `gio launch` on a real X server | ✅ |
| Drop on the GNOME Shell dock | — | 👤 (B5, B6) |
| Drop on the KDE Plasma panel / desktop icon | — | 👤 (C4, C5) |
| "Open With" in Files / Dolphin | Launcher and MIME types validated by tests; not the menus | 👤 (B7, C6) |
| Drop onto the raw executable in a file manager | Not uniformly supported by Linux file managers | ❌ use the launcher or window |
| Docker (x86-64), `ghcr.io/marcelpetrick/searchifymypdf` | `scripts/docker_smoke.sh` in CI; public image also tested with Compose | ✅ CLI only |

## Windows (preview, #10)

The runner is Windows Server 2022. It is not proof for Windows 10 or 11.

| What | Evidence | Status |
| --- | --- | --- |
| x86-64: `searchify-pdf-<v>-windows-x86_64.exe` | Unit, UI and OCR integration tests; executable smoke test | ✅ on Server 2022 |
| Ctrl+C and Ctrl+Break in a console with `--cli` (not after a drop, where the window or the message cancels) | `tests/native/test_windows.py`: real console events, exit code 1, nothing left behind | 🔶 |
| Started by the Windows shell with files; spaces, umlauts, long paths | same file: `ShellExecute`, what Explorer uses after a drop | 🔶 |
| Shortcut (`.lnk`) started with files and a folder; settings beside the `.exe` | same file: shortcut made with `WScript.Shell` | 🔶 |
| Dragging with the mouse onto the `.exe` or a shortcut | — | 👤 (D2–D4) |
| Windows 10 and 11, SmartScreen warning | — | 👤 (D1) |
| Windows Search finds the copy | [`windows-search.md`](windows-search.md) | 👤 (D6) |

## macOS (preview, #11)

| What | Evidence | Status |
| --- | --- | --- |
| 15+ Apple silicon: `searchify-pdf-<v>-macos-arm64` | Unit, UI and OCR integration tests; executable smoke test | ✅ |
| 15+ Apple silicon: application bundle `…-macos-arm64.app.zip` | `tests/native/test_macos.py`: unpacked, metadata and signature checked, OCR | 🔶 |
| 15+ Intel: `…-macos-x86_64` and `….app.zip` | Same tests on `macos-15-intel`; built from source, a release may lack it ([why](owner-decisions.md#6-intel-macs)) | 🔶 |
| Files and folders opened through Launch Services, also while running | `tests/native/test_macos.py`: `open -a` | 🔶 |
| Settings beside the `.app`, bundle unchanged | same file | 🔶 |
| Dragging onto the Finder or Dock icon | — | 👤 (E3–E6) |
| First start of a download (Gatekeeper, app translocation) | — | 👤 (E1, E2) |
| Spotlight finds the copy | — | 👤 (E9) |
