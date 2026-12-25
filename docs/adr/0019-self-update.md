# 0019 — Self-update with signed checksums (stage 2)

- Status: accepted (issue #2 stage 2; follows ADR 0014)
- Date: 2026-12-24

## Context
ADR 0014 tells users about a new release and opens its page. Stage 2 lets the packaged
executables install it. `SHA256SUMS` lies beside the executable on the release page, so
whoever can replace one can replace the other: replacing the running program needs a
signature that is checked against something already on the user's computer. The check must
work offline, add little to the bundle and rest on maintained cryptography. The project has
no signing key yet, and the owner creates it.

## Signature: options

| Option | Offline check | Dependency | Assessment |
| --- | --- | --- | --- |
| **Raw Ed25519 with `cryptography`** (chosen) | Yes, 32-byte key in the app | None new: `cryptography` is already in `uv.lock` and in the bundle through OCRmyPDF → pdfminer.six | One library call; signing and manual checks work with OpenSSL 3, which the release runner has |
| minisign | Yes | `py-minisign` (0.21.1, ISC, one maintainer) or an own parser for its format | Also Ed25519, plus key id and trusted comment. We need neither: the file name carries the version. The parser or package would be additional code to trust |
| Sigstore / GitHub attestations | Possible with a bundle and a trusted-root file. GitHub's documentation asks to regenerate that file when new signed material is imported | `sigstore` (4.6.0, Apache-2.0) with its own dependency tree, or the GitHub CLI | Proves which workflow built a file, without a long-lived key. But an app that is rarely updated would carry an ageing trust root. Useful as an addition for people who check by hand |
| Authenticode / notarization | Yes, by the OS | None | Platform-specific, not available on Linux, needs paid identities (#12). Complements this |

Sources, read 2026-12-24: PyPI pages of `py-minisign` and `sigstore`, the minisign format
description, GitHub "Verifying attestations offline", `cryptography` Ed25519, OpenSSL 3.0
`pkeyutl` (Ed25519 needs `-rawin`).

## Decision
**Trust** (`updater/trust.py`, `updater/keys.py`)
- The release carries `SHA256SUMS.sig`, the 64-byte Ed25519 signature over the exact bytes of
  `SHA256SUMS`. `TRUSTED_KEYS` lists the accepted public keys; several are allowed for
  rotation. No setting, option or environment variable adds one.
- **Fail closed:** `TRUSTED_KEYS` is empty today. Then the app behaves exactly as in ADR 0014.
- Order: both small files → signature → strict parsing → exact file name → download →
  hash of the file on disk → permissions → swap. Nothing unverified is parsed beyond the
  signature, made executable or moved into place.
- **Version binding:** the signed lines contain names such as
  `searchify-pdf-1.2.3-linux-x86_64`. The app builds the expected name from the offered
  version, its OS and architecture, and accepts only a version higher than its own. An old
  signed list offered as a new version does not contain that name. Test builds
  (`v1.2.3-alpha.1`, drafts) carry the plain number `1.2.3` in their names, therefore
  `sign_release.sh` signs only plain `vX.Y.Z` tags.

**Download** (`updater/download.py`): addresses are built by the app, not taken from the API
answer. OS certificate store, HTTPS-only redirects, 500 MB and one hour at most, free-space
check, Cancel. The file is created exclusively, with mode 0600, beside the executable.

**Swap** (`updater/swap.py`): the platform step is the `SwapStrategy` protocol (`swap`,
`restore`); a `.app` bundle can add its own implementation. Until then an executable inside
a `.app` reports "unsupported" and offers the release page.
- Linux/macOS: hard link the installed file to `NAME.before-update` (copy where links are
  not supported), then `os.replace`. The name always refers to a complete executable.
- Windows: rename the running `NAME.exe` to `NAME.before-update.exe`, then move the new file
  in; undone if the second rename fails. The old file is deleted on a later start.
- The installed file **keeps its name**, even if that contains the old version number,
  because launchers and shortcuts point at it. Permissions are kept. Settings are not
  touched.

**Restart and rollback** (`updater/service.py`): a journal is written before the swap. The old
process starts the new version with `PYINSTALLER_RESET_ENVIRONMENT=1` (PyInstaller ≥ 6.9
would otherwise treat it as a child that shares the old unpacked files) and waits. The new
version removes the journal when its window runs (GUI) or when the hidden
`--confirm-update` start gets that far (CLI); only then does the old one exit. If the new
version ends first, the old one puts the previous version back. After 120 seconds without
an answer the user is told, and both versions stay. While the journal exists, no further
update starts: it would replace the kept version. The updater never kills a process.

| Interrupted | What is on disk | Next start |
| --- | --- | --- |
| while downloading, before the swap | old version, leftovers | old version removes the leftovers |
| Windows, between the two renames | no `NAME.exe`, `NAME.before-update.exe`, journal | starting `NAME.before-update.exe` puts it back and continues |
| after the swap, before the confirmation | new version, previous version, journal | the new version confirms itself; if it does not work, start `NAME.before-update` |
| after the confirmation | new version, perhaps the previous one | the previous one is removed |

**Several instances:** a lock allows one update at a time. If another copy of the same file
runs, the update stops and says so, because that copy would start its OCR workers from the
replaced file.

**When it is offered:** only packaged executables (not Docker, wheel, source or AppImage)
for a published platform, in a writable folder, with no batch running. Otherwise the release
page is offered as before. GUI: *Check for updates* → confirmation → progress with Cancel →
restart. CLI: `--update` asks on the terminal; without one it exits with 3.

## Tests
Unit tests cover every refusal and an interruption after each file operation; integration
tests restart real processes with small stand-ins. `tests/e2e/test_packaged_update.py`
updates real PyInstaller executables on Linux: the old one is a test build made from a
temporary copy of the sources with a throwaway public key and version 0.0.1, the new one is
the executable that is shipped. An offline container plays GitHub over TLS. The shipped
application has no option, variable or setting that adds a key or changes the address.
Windows and macOS executables are not tested this way yet.

## Consequences
- `cryptography` becomes a declared dependency at the version that was already locked.
- The first version that contains a key must still be installed by hand.
- The private key becomes the most sensitive secret of the project; see
  [`docs/release-signing.md`](../release-signing.md).
- `updater/` is excluded from mutation testing: a changed line could replace files or start
  processes in earnest.
- Not covered: withheld updates (the app cannot know), instances of other users, and any
  program that can already write to the app folder.
