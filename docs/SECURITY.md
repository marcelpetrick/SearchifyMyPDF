# Security policy

Searchify PDF processes untrusted PDFs locally with native parsers (Tesseract, Leptonica,
QPDF, PDFium). The OCR worker and PDF service apply platform-specific sandboxing.
Linux and macOS restrict file access and networking. On Windows the one-file app uses
an AppContainer that restricts both too; if its self-test fails, and by default when
running from source, Low integrity limits writes only. See [`docs/security-review.md`](security-review.md) for the platform
limits and residual risks.

The self-update accepts only releases signed with a key built into the app; it is inactive
until such a key exists. See [`docs/release-signing.md`](release-signing.md).

## Reporting a vulnerability

Please report privately via GitHub's **Report a vulnerability** (Security tab →
Advisories) for `marcelpetrick/SearchifyMyPDF`. Include the version (`searchify-pdf
--version`), platform and, if possible, a synthetic reproducer. Do not attach personal
documents.

## Supported versions

Fixes are shipped in new releases while the project is in 0.x. Use the
[latest stable release](https://github.com/marcelpetrick/SearchifyMyPDF/releases/latest).
