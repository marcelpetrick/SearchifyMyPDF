# 0018 — Installable OCR language packs

- Status: accepted (issue #3; extends ADR 0006)
- Date: 2026-12-24

## Context
The app bundles English and German. Other languages need their own Tesseract model, and
the executable has a size budget, so no more are bundled. Tesseract reads all models of a
run from **one** folder, while the bundled models live in the read-only bundle and
installed ones must live in a folder the user can write to.

The OCR worker may read only its source and the runtime (ADR 0016). Ways to present both
sets as one folder were tried on Linux inside the real sandbox (Landlock ABI 11,
Tesseract 5.5.5), with one model standing in for a bundled and an installed pack:

| Folder inside the worker's temporary folder | Tesseract | Installed pack |
| --- | --- | --- |
| Symbolic links | fails, target not readable | safe |
| Symbolic links + read grant on the pack folder | works | every pack readable |
| Hard links | works | **a sandboxed process can overwrite it** |
| Copies | works, 38 ms for 2 × 7.9 MB | safe, not readable |

The hard link fails because the worker may write to its temporary folder, and the link
is the same file as the installed pack.

## Decision
- **Catalogue:** tessdata_fast 4.1.0, the release already bundled, with size and SHA-256
  per pack. `scripts/generate_language_catalog.py` computes both from the real files,
  downloaded or read from a folder (`--from`). The files of the first catalogue were also
  compared with the Git blob hashes that GitHub lists for the 4.1.0 tag: all 34 match.
- **First set:** 20 major European languages in Latin script; Russian, Ukrainian,
  Bulgarian, Serbian; Greek; Arabic, Hebrew; Hindi; Chinese (simplified, traditional),
  Japanese, Korean. This covers the large European document languages and at least one
  language per script family that needs its own quality test.
- **Install only on request** (*More languages…* or `--install-language`), from the pinned
  HTTPS address or a local file. Redirects must stay on HTTPS, certificates are checked
  against the operating system's store, reading stops above the catalogued size, and the
  client name is generic (as in ADR 0014). The data stays in memory until its checksum is
  verified, then the file is published atomically, so cancelling leaves nothing behind. A
  local file is recognised by its content; one that is not in the catalogue is rejected.
- **Storage:** a folder beside the settings file in use, so packs follow the portable
  default and the profile opt-in (ADR 0008, 0012). When the settings move, the packs are
  copied along. In a read-only folder the message names both ways out.
- **Built-in languages** come first: they can be neither installed as a pack nor removed.
- **Verify on use:** the checksum is checked again whenever a pack is copied for a run.
- **Own reasons:** a selected language that is not installed fails with
  `language_missing`, a changed file with `language_damaged`; both name the language.
- **Per run, copy the configured models** into the private temporary folder and point
  `TESSDATA_PREFIX` there. The sandbox then needs no new grant on any platform, and
  `sandbox_windows.py` needs no change. When every configured language is bundled, the
  bundle is used directly, as today.

## Consequences
- Each document with an installed language costs a copy of its models in temporary space.
- The copy approach is measured on Linux only. macOS and Windows still need a run.
- One language per script family is tested against ground truth, by character edit distance
  and, where the script separates them, by words. The packs come from the catalogue; a
  missing one skips the test locally and fails it in CI. The other languages are offered
  untested.
- Korean is offered although it is weak: Tesseract's automatic page layout analysis loses
  part of the text (`docs/benchmarks.md`). Another layout mode read the test page
  correctly, but it would change every language and needs its own evaluation.
- Tesseract 4 does not say where its language data is (only from source with a system
  Tesseract; every packaged build brings Tesseract 5). Installed packs then need
  `TESSDATA_PREFIX` set to that folder; without it, the app reports the language as not
  installed. Not tested.
- Hindi is offered although some words are damaged in the PDF text layer that OCRmyPDF
  writes. The recognition itself was correct.
