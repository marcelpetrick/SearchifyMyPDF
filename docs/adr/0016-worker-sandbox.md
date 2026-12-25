# 0016 — Sandbox the OCR worker on Linux (Landlock + seccomp)

- Status: accepted
- Date: 2026-11-12

## Context

The worker process (ADR 0003) hands untrusted PDFs and page images to native parsers:
qpdf (pikepdf), Leptonica, Tesseract. A memory-safety bug in one of them runs attacker
code with the user's privileges: it could encrypt or delete the user's documents or
send them away. The security review (A20, row 16) tracked this as residual risk #13.

Options considered:

- **bubblewrap/firejail:** not installed everywhere, can't be bundled cleanly, and
  unprivileged user namespaces are restricted on current Ubuntu (AppArmor). It would
  silently fail exactly where most users are.
- **A separate sandbox launcher:** more moving parts, and it would also need namespaces.
- **Self-applied Landlock + seccomp in the worker:** unprivileged and inherited by every
  child (Tesseract), with no extra binaries. Needs only `prctl(PR_SET_NO_NEW_PRIVS)`.

## Decision

Before parsing anything, the worker restricts itself (`engines/sandbox.py`):

1. `no_new_privs`, so the restrictions can't be shed through setuid binaries.
2. **Landlock, files:** every write right (write, truncate, create, remove, rename,
   link) is denied except beneath the worker's private temporary folder (plus
   `/dev/null`, which helper processes open read-write). The engine creates that folder
   per document, passes it as `TMPDIR` and removes it afterwards, even after a kill.
   The output is opened *before* the sandbox applies, and OCRmyPDF writes through
   that handle, so the destination folder and the output path need no grant at all
   (since 0.27.0).
   **Reading** (since 0.25.0) is allowed only for the source file, those writable
   paths and the runtime (`runtime_read_dirs`): the system folders (`/usr`, `/lib*`,
   `/etc`, `/opt`, `/proc`, `/sys`, `/dev`, …), the Python installation and import path,
   the `PATH` and `LD_LIBRARY_PATH` entries (with their prefix, e.g. `/opt/brew`), the
   PyInstaller bundle and `TESSDATA_PREFIX`. A folder that is the home folder or
   contains it is never granted, so the working directory or `~/.local/bin`'s parent
   can't open the user's documents. `/proc` is safe to grant because Landlock forbids
   ptrace-style access (e.g. `/proc/<pid>/environ`) to processes outside the sandbox.
3. **Landlock, network (ABI ≥ 4, Linux 6.7):** no TCP connect or bind.
4. **seccomp:** `socket()` only for `AF_UNIX`, no `io_uring_setup`, and foreign
   syscall ABIs (i386 `int 0x80`, x32) refused. This closes UDP/raw sockets and works
   on older kernels without Landlock networking.

The sandbox is best effort. Layers the kernel doesn't support are skipped, and the
worker logs one line saying what is active. `SEARCHIFY_PDF_SANDBOX=off`
turns it off for troubleshooting; `SEARCHIFY_PDF_SANDBOX=allow-reads` keeps everything
but the read restriction, for installations with runtime files in unusual places. When coverage.py measures a worker (test suite only;
it isn't shipped), its data folder is also writable.

### macOS and Windows (since 0.27.0)

The same `sandbox.apply` call has a layer for each platform:

- **macOS: a Seatbelt profile** (`sandbox_init`, `sandbox_darwin.py`). It is inherited
  and can't be lifted. On top of `(allow default)` it denies:
  - every write except the writable folders and files;
  - IP networking (outbound, inbound, bind);
  - reading file *contents* where user data lives (`/Users`, `/Volumes`, `/Network`,
    the temporary folders), except the runtime folders, the executable and the named
    files. Metadata stays readable, so path lookups work.
- **Windows: Low integrity** (`sandbox_windows.py`). The writable folders (inheritably)
  and files get a Low mandatory label first. Then the process lowers its own token to
  Low, which it can't raise again and Tesseract inherits. Windows then refuses writes
  to everything the user owns. Low integrity doesn't restrict reading or networking.
  It is the fallback for the AppContainer below. If a label can't be set, the token isn't
  lowered. The output is written through a handle opened at Medium integrity
  before lowering, so it never carries a Low label and the destination folder needs
  none.

### Windows AppContainer

Checked on the native runner (Windows Server 2022) in the runs 51670829819 and 51677395899:

| What | From source | Packaged app |
| --- | --- | --- |
| Worker and PDF service report the AppContainer from their own token | yes | yes |
| Reading and writing a file that wasn't granted is refused | yes | yes |
| Connecting to a server on the internet is refused (`WinError 10013`), while the same connection works from outside the container | yes | not tested |
| Connecting to a listener on the same machine fails, the listener sees nothing, a control connection arrives | yes | yes |
| OCR of the built-in English page | yes | yes |
| Loading every offered language, German included | yes | yes |
| Converting a document | yes, German included | yes, the layer wasn't recorded for that process |
| Three documents, two workers, umlauts in the paths | yes, in a separate diagnosis run | not tested |
| The grant on the Python environment is gone after closing | yes | not tested |

**Not proven yet:**

- What was changed after those runs: starting the children from a private copy of the
  executable, and removing the grants before Low integrity takes over (both below). The
  smoke test now also has every worker of a packaged batch report its layer.
- Windows 10 and 11, and cleaning up after a crash.
- An elevated app. It is expected to use Low integrity: there PyInstaller 6.22.3 insists
  that a child runs the same executable as its parent, which the private copy isn't.
- **LPAC doesn't work from source:** the environment's `python.exe` can't start the base
  Python in it. The self-test noticed and the app used Low integrity. The cause is unknown,
  and the packaged app wasn't tried.

An AppContainer without capabilities closes the gap Low integrity leaves: no network, and
no access to any file whose permissions don't name the container. It has to be set when a
process is created, so the application applies it
(`engines/containment.py`, Win32 calls in `engines/win32_container.py`), not the worker.

- **Grants.** Only files of the application get an entry for the container:
  - the `_MEI…` folder the one-file build unpacked itself into for this run (read);
  - a data folder of this run (read). It holds a copy of the executable, from which the
    children are started, because the unpacked child reopens the archive in it. The
    executable itself keeps its permissions (see "Grants lock Low integrity out");
  - each child's private work folder (read and write), which is deleted afterwards.
- **User documents** keep their permissions. The application opens the source and the
  output and passes the worker two open handles. The PDF service gets bytes as before.
- **From source** the runtime is a Python installation other programs may share, so the
  default stays Low integrity. `SEARCHIFY_PDF_SANDBOX=appcontainer` opts in, and adds
  temporary entries to the environment, the base Python and the package. The language data
  in `TESSDATA_PREFIX` is copied to a folder of this run instead: Tesseract ignores a
  folder it can't see and silently uses the data beside its executable. Installed (not
  one-file) builds and network shares also stay on Low integrity.
- **Self-test.** Once per run, before any document is opened, the real worker converts a
  built-in page in the container, loads every language the application offers, one by one,
  and must be refused a file it wasn't given
  (`engines/preflight.py`); the PDF service must answer too. Otherwise every child uses
  Low integrity for the rest of the run.
- **No downgrade per document.** A document that fails in the container is not retried
  outside it, because a crafted PDF could fail on purpose. Only a failed process
  launch, which happens before anything reads the document, switches layers.
- **Grants lock Low integrity out.**
  - *Measured* (Windows Server 2022): while the permissions of a file or folder contain an
    entry for an app container, a process at Low integrity gets "Access is denied" for
    listing, stat and reading, although the entries for Users are unchanged. A process
    started then can't even import its modules. Once the entry is removed, all works again.
  - *Documented* by Microsoft: an object without a label counts as Medium, and the default
    policy refuses only writes from a lower level
    ([Mandatory Integrity Control](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control)).
    We found no documentation of the effect above.
  - So the two layers never use the same files at the same time. When a launch fails, the
    application stops using the container, lets running documents finish (at most
    30 minutes, the default time limit of a document), ends the idle PDF service, removes
    the grants, including the one on the work folder of the failed launch, which the next
    child uses, and only then starts a child at Low integrity. Ending the documents
    instead would fail them because of the sandbox. A worker still running after that
    time loses its grants and may fail. The PDF service is restarted whenever the layer
    has changed. Leftovers of crashed runs are removed at the first start of a parser,
    whatever `SEARCHIFY_PDF_SANDBOX` says.
  - Running copies of the application share the executable, so it must not get a grant.
    An explicit Medium label on it might also help, but that is neither documented for this
    case nor measured, and it would change a file other copies use. The private copy costs
    the size of the executable (about 100 MB) in the temporary folder per run. It relies on
    the variable `_PYI_ARCHIVE_FILE`, with which PyInstaller recognises its own children
    and which it calls private; the version is pinned, and the self-test step
    `runtime folder` fails if a child unpacks itself again.
  - **Remaining limitation, from source only:** the Python installation gets the grant. A
    second copy at Low integrity on the same installation fails while the first one uses
    the container. The message then names the other process.
- **Cleanup.** Each run has its own container name, so instances can't reach each other's
  work folders or remove each other's grants. A journal in the temporary folder is
  written first; the next start undoes what a crashed run left.
- **LPAC** (`SEARCHIFY_PDF_SANDBOX=lpac`) also drops what Windows grants to all
  application packages. It is opt-in, because it doesn't work from source yet (see above).
- **Limits.** Parallel documents of one run share a container, so a compromised worker
  could read another work folder of the same run. Files Windows makes readable to all
  application packages (system folders, Program Files) stay readable.
- **The null device** can't be opened from inside (`open null device: PermissionError` in the
  status). That is how Windows treats an AppContainer and is expected: helpers get the null
  device the application opened for the worker instead, which the step `null device` checks.

`searchify-pdf --sandbox-status` runs the self-test and prints the layer both processes
report, taken from their own token, and the result of each step. For the network it first
connects to its own listener as a control, and afterwards asks the listener whether anything
arrived from the worker, because a blocked attempt may just time out. It works on every
platform.
`SEARCHIFY_PDF_SANDBOX=low` selects Low integrity. `SEARCHIFY_PDF_LOG=info` prints the layer
each worker of a real conversion reported, by process number, without naming documents.

**Together with other features.** A run with installed language packs (ADR 0018) uses the language
folder made for it inside the worker's own folder; the container's general copy doesn't replace
it. Children in the container get no part of the user's console, as all others, so Ctrl+C reaches
the application only.

## Consequences

- With the sandbox active, the Linux worker restricts reads to its source and runtime
  paths plus allowed writable paths. macOS restricts reads in the user-data locations
  covered by its profile. Both platforms restrict writes and network access. Windows
  Low integrity restricts writes; the AppContainer restricts reads and network access too,
  as far as listed above.
- The main process no longer parses PDFs: inspection, validation, rendering and
  re-encryption run in the sandboxed PDF service (ADR 0017, since 0.26.0).
- Tests drive the logic against a fake libc and check the real kernel restrictions
  in a child process (`tests/unit/test_sandbox.py`); all OCR integration tests and the
  packaged end-to-end tests run with the sandbox on.
