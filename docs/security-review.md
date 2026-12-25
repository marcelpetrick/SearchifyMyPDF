# Red-team review of the first working prototype (VISION §11, A20)

The initial review covered version 0.16.x on 2026-11-10. At that point, the packaged
Linux executable, CLI and Docker image ran native PDF and image parsers with the
process's ordinary privileges. Rows 16–17 describe the sandboxing,
rows 18–21 the self-update and row 22 the language packs added since then.

| # | Area | Finding / threat | Mitigation | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Overwrites | A crafted name could make the copy path equal the original or a hard link to it | Alias checks (same inode, case-insensitive equality), symlink destinations rejected | `test_destination_problem`, `test_destination_symlink_rejected` |
| 2 | Overwrites | Two instances writing the same copy | Per-target `O_EXCL` lock, stale recovery by atomic rename, no-clobber `link` | `test_simultaneous_instances_never_race_on_one_output` |
| 3 | Interruption | Kill during OCR leaves partial files | Hidden staging + validation; leftovers removed under lock on next run; previous copy untouched | `test_hard_kill_during_ocr_then_recovery`, `test_overwrite_failure_keeps_previous_output` |
| 4 | Traversal | Symlink loops / links to elsewhere in folders | Directory symlinks never followed, symlinked files skipped and reported | `test_symlinks_not_followed_in_folders` |
| 5 | Resource exhaustion | Huge pages / endless OCR | Per-document timeout kills the whole process group; bounded workers/queue; memory-aware Auto | `test_engine_timeout_kills_tesseract`, `test_unusually_large_page`, `test_worker_limit_is_respected_and_timed` |
| 6 | Subprocess boundary | Shell injection via file names | Argument arrays only, JSON request to the worker, no shell | code review, `test_malformed_launch_arguments` |
| 7 | Frozen relaunch | Worker could relaunch the GUI | Worker flag handled before UI import; page workers are threads | `test_entry_point_dispatch`, packaged E2E |
| 8 | Settings corruption | Malformed/huge/hostile settings file | Size limit, strict schema, data-only JSON, defaults + backup, never executed | `test_malformed_file_recovers_with_backup`, `test_oversized_file_is_malformed` |
| 9 | Protected documents | Signatures invalidated, encryption bypassed or weakened, passwords or decrypted content leaking | Signed PDFs rejected. Password PDFs only with the user's password; owner-restricted only when opted in (ADR 0011). Copies re-encrypted with the same password and permissions (AES-256, random owner password when unknown); decrypted data and text cross-check renderings (ADR 0013) only in a private 0700 temp folder, always removed; passwords memory-only, never in argv, settings, logs or `repr` | `test_protected_pdfs.py`, `test_real_restricted_scan_is_processed_when_enabled`, `test_protected_pdfs_with_password_file_and_restricted_opt_in`, `test_password_protected_source_is_checked_and_left_alone` |
| 10 | Privacy | Statistics leaking paths/content | Statistics opt-in, contain no paths or text | `test_json_roundtrip_has_no_paths_or_text` |
| 11 | Library path | Bundled `LD_LIBRARY_PATH` leaking into `xdg-open` | `external_env` restores the original path | `test_external_env_restores_library_path` |
| 12 | Supply chain | Tampered language data / actions / dependencies | SHA-256 pinned tessdata, `uv.lock` with hashes (`--require-hashes` in Docker), actions pinned to SHAs, Dependabot | `scripts/fetch_tessdata.sh`, workflows |
| 13 | Release tampering | Rebuilt or swapped binaries | Release promotes the tested artifacts and verifies `SHA256SUMS` again after download. Manual runs create a draft by default. Docker images include provenance and an SBOM. | `.github/workflows/release.yml`, `docker.yml` |
| 14 | Docker | Container running as root on host files | Runs as uid 1000, no network needed (`--network none` in smoke test) | `scripts/docker_smoke.sh` |
| 15 | Update check | Unwanted network traffic, spoofed answer, opening a hostile URL | Only on explicit request; one GET with a generic client name; TLS verified against the OS store; answer size-capped and schema-checked; pre-releases ignored; only this project's release URLs (https) are opened; nothing downloaded (ADR 0014) | `test_updates.py`, `test_open_url`, `test_check_for_updates`, native smoke step 6 |
| 16 | Native parser exploit | A crafted PDF/image takes over qpdf, Leptonica or Tesseract in the worker and damages or sends away the user's files | The worker applies the platform restrictions in ADR 0016 before parsing. Linux uses Landlock and seccomp. macOS uses Seatbelt with read restrictions in covered user-data locations. Windows uses Low integrity to restrict writes; the one-file app uses an AppContainer that also restricts reads and network access when its self-test passes (ADR 0016 lists what was proven on Windows). The worker opens the output handle before applying sandbox restrictions. | `test_sandbox.py` checks the kernel restrictions in a child process. Native runners and Linux CI run the OCR integration tests. |
| 17 | Parser exploit in the application | A crafted PDF takes over qpdf or PDFium while the application inspects, validates, renders or re-encrypts it | A long-lived PDF service receives document bytes over a pipe and applies the platform restrictions in ADR 0017. The client bounds and type-checks replies. A crash or timeout fails one document. | `test_pdf_service.py` (invalid answers, crash, timeout, real sandboxed service) |
| 18 | Self-update: tampered release | Someone who can change a release, or intercepts the download, makes users run their executable | `SHA256SUMS` must carry an Ed25519 signature by a public key built into the app; signature, then file name, then hash are checked before the file becomes executable or replaces anything. No key is built in yet, so self-update is off (ADR 0019) | `test_updater_trust.py`, `test_untrusted_releases_change_nothing`, `test_packaged_update.py` (real executables), `test_attacks_never_run_or_replace_anything`, `test_release_signing.py` |
| 19 | Self-update: downgrade and version confusion | A genuine but old or test build is offered as the new version | Only a higher version is accepted; the signed list must contain the exact file name with version, OS and architecture; only plain `vX.Y.Z` tags are signed, since test builds carry the final version number | `test_downgrade_and_unusable_versions_are_refused`, `test_only_final_versions_are_signed` |
| 20 | Self-update: interruption | Power loss, full disk, a second instance or a broken new version leaves no working app | Same-folder atomic renames, journal, lock; the previous version stays until the new one confirmed its start, and is put back when the new one ends early; other running copies stop the update; the updater never kills a process | `test_power_loss_between_steps`, `test_power_loss_before_the_swap`, `test_power_loss_after_the_swap`, `test_new_version_that_fails_is_rolled_back` |
| 21 | Self-update: unwanted or unbounded traffic | Downloads without consent, endless or redirected transfers | Explicit request plus confirmation (never without a terminal on the command line); URLs built by the app; HTTPS-only redirects, OS certificate store, size and time limits, Cancel | `test_never_without_a_terminal`, `test_download_limits`, `test_redirects_must_stay_on_https` |
| 22 | Language packs | Tampered or oversized model, unwanted traffic, a worker changing an installed pack | Installed on explicit request only. HTTPS including redirects, OS certificate store, generic client name, reading stops above the catalogued size. Size and SHA-256 must match the built-in catalogue before the atomic publish and on every use; file names come from the catalogue only. The sandboxed worker gets private copies (ADR 0018) | `test_language_packs.py`, `test_language_engine_cli.py`, `test_language_dialog.py`, `test_language_packs_ocr.py` |

Residual risks (tracked as issues): memory-safety bugs in native parsers. The OCR worker
and the PDF service are sandboxed on every platform (rows 16–17, ADRs 0016–0017). On
Windows the one-file app uses an AppContainer, which refused reads, writes and network
access on Windows Server 2022 (runs 51670829819 and 51677395899; ADR 0016 lists what is proven and what
isn't). When its self-test fails, and by default when running from source, Low integrity
remains. That only blocks writes: a compromised parser can then still read the user's files
and use the network (#13). `--sandbox-status` shows which layer is active. No binary signing
yet (#12).

Self-update (rows 18–21): whoever holds the private signing key, or can run the release
workflow with its secret, can sign an update; `docs/release-signing.md` lists the
protections. An attacker who controls the release page can withhold updates, which the app
cannot notice. A process of the same user that can write to the app folder can replace the
executable without any updater. Copies running under another user account may be invisible
to the check for other instances.
