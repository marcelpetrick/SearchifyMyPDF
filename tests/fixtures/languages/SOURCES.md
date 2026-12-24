# Ground-truth pages for other scripts

Synthetic A4 pages at 300 dpi, rendered from the texts in `tests/language_samples.py`
(written for this project) by `scripts/render_language_samples.py`. Committed as images so
that tests need neither the fonts nor text shaping. No font file is included here.

| Pages | Font | License |
| --- | --- | --- |
| `pol`, `rus`, `ell` | Noto Sans 2.015 | SIL Open Font License 1.1 |
| `ara` | Noto Sans Arabic 2.013 | SIL Open Font License 1.1 |
| `hin` | Noto Sans Devanagari 2.007 | SIL Open Font License 1.1 |
| `chi_sim`, `jpn`, `kor` | Noto Sans CJK 2.004 | SIL Open Font License 1.1 |
| `heb` | DejaVu Sans 2.37 (Noto Sans Hebrew has no digits or full stop) | Bitstream Vera license, see `../fonts/LICENSE-DejaVu.txt` |

Rendered 2026-12-24 with Pillow 13.0.0, Raqm 0.11.0. Test-only; not shipped.
