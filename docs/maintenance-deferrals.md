# Maintenance deferrals

Known problems that are not fixed yet. An entry here does **not** silence any check: the
daily dependency audit keeps failing until the problem is fixed.

## CVE-2026-137940 — Pillow `ImageMath` divide/modulo crash

| Field | Content |
| --- | --- |
| IDs | CVE-2026-137940, [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) |
| Severity | medium |
| Vulnerable range | Pillow <= 13.0.0; no patched version listed |
| Affected version in use | Pillow 13.0.0 (`uv.lock`) |
| Audit status | `scripts/audit_dependencies.sh` fails since 2026-12-22 |
| Recorded | 2026-12-24 |
| Next review | 2026-12-31 |

**Flaw.** In `PIL.ImageMath`, integer divide or modulo of INT32_MIN by -1 on mode `I`
images kills the process.

**Fixed release.** None. The newest Pillow release is 13.0.0 (2026-10-16).

**Attempted remedies.** `uv lock --upgrade` keeps Pillow 13.0.0.

**Reachability: not reachable through the locked code.**

- A search over all Python files of the locked `site-packages` found that only
  `PIL/ImageMath.py` itself imports or uses `ImageMath` or `_imagingmath`. No other
  locked package calls it, and Searchify does not either.
- Defence in depth: both processes that parse documents (the OCR worker and the PDF
  service) make `PIL.ImageMath` and `PIL._imagingmath` unimportable at start
  (`engines/pillow_guard.py`), proven in real child processes by
  `tests/integration/test_pillow_guard.py`.

The search is valid for the locked versions of the date above. Repeat it after dependency
updates while this entry is open.

**Impact if it were reached.** A crash of a sandboxed parser process (ADR 0016, ADR
0017), so one document fails.

**Decision.** On 2026-12-25 the owner accepted this risk for the next release with Pillow
13.0.0 (alternative 2). The audit stays red and is not silenced. The acceptance ends with
the first Pillow release that fixes the flaw; the entry is reviewed again on 2026-12-31.

**Alternatives.**

1. Update to a fixed Pillow release as soon as one exists.
2. Keep 13.0.0 and accept the red audit until then.
3. Add a time-limited audit ignore. This hides the finding and is the owner's decision.

**Recommendation.** Alternative 2 until a fixed release exists; then update both pins
(`pyproject.toml` pins Pillow for development, `uv.lock` carries the runtime copy) and
remove the guard.
