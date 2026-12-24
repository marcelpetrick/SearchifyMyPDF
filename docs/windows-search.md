# Finding text in searchable PDFs with Windows Search (A19)

Searchify PDF embeds text in the copy. Whether Windows *finds* a word from the body also
depends on Windows indexing, which the app never changes.

**Status: manual check pending** on Windows 10 and 11. It is step D6 of the
[manual test script](manual-test-script.md).

## Check it, step by step

1. Download the [English sample letter](https://github.com/marcelpetrick/SearchifyMyPDF/raw/main/tests/fixtures/real/lbj1964_maddox_memo_typewritten.pdf)
   into **Documents** (a folder Windows indexes by default) and convert it by dragging it
   onto the program. The copy ends in `_searchable.pdf`.
2. Open the copy, press Ctrl+F and look for `Tonkin`. If this finds nothing, the problem is
   the text recognition and not Windows: stop and report that.
3. Open Start, type `Indexing Options` and open it.
   1. *Documents* must be covered by the listed locations (*Users*); otherwise *Modify*.
   2. *Advanced* → tab *File Types* → select `pdf`. Note the **Filter Description**. Choose
      **Index Properties and File Contents** → *OK*. Windows may rebuild the index.
4. Wait until *Indexing Options* shows *Indexing complete*. This can take from minutes to
   hours, and Windows slows it down while you use the computer.
5. Open *Documents* in Explorer and type `Tonkin` into the search box at the top right.
   Expected: the copy is listed, the original scan is not. (The word is in neither name.)
6. Report the Windows version, the *Filter Description* and the result.

## If the copy is not found

- **Filter Description** says that a filter is not found: Windows has no PDF filter
  registered. A PDF program that brings one can add it.
- The description names another PDF program: its filter replaced the one of Windows. Users
  report *Reader Search Handler* as the name of the filter that Windows brings itself.
- Searching elsewhere: *Settings → Privacy & security → Search* (Windows 11 also calls it
  *Searching Windows*). *Classic* covers the libraries and the desktop, *Enhanced* the whole
  computer. *Customize search locations* adds a folder.
- Files that are only online (OneDrive) are not indexed until they are downloaded.
- Password-protected copies may not be indexed.

## Why this is not automated

GitHub's Windows machines run Windows **Server**. Microsoft documents for Server 2016 that
the Windows Search service is disabled by default, so it is expected to be off on the runner
too; the first log of the probe below has to confirm that. Whether a Server finds a word
says nothing about a normal Windows 10 or 11. Installing or enabling the service, changing
its scope and waiting for an index would test Microsoft's server configuration, not this
application.

What runs on every native build is `scripts/probe_windows_search.ps1`: it prints the state
of the service and the registered PDF filter into the log and changes nothing. What is
tested automatically is the part that belongs to the application: the copy contains the
right text (`docs/benchmarks.md`).

## Sources (read 2026-12-24)

- Microsoft: [Search indexing in Windows](https://support.microsoft.com/en-us/windows/search-indexing-in-windows-10-faq-da061c83-af6b-095c-0f7a-4dfecda4d15a)
  — Classic and Enhanced, *Advanced* → *File Types*.
- Microsoft: [Windows Search is disabled by default](https://learn.microsoft.com/en-us/troubleshoot/windows-server/shell-experience/windows-search-is-disabled-by-default)
  (Windows Server; seen as a search result excerpt).
- *Reader Search Handler*: only [user reports](https://voidtools.com/forum/viewtopic.php?p=60300),
  no Microsoft page found. This is why step 3 asks for the name.
