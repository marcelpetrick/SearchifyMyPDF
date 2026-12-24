# Manual test script

For testers on a real desktop. You need no programming knowledge and no command line.
Plan about 15 minutes. Do part A, then the part for your system, then part F.

**Never use your own private documents for a report.** Use the sample files below. Do not
attach files, and check that a screenshot shows no names, folders or documents of yours.

What cannot be automated and is checked here: dragging with the mouse onto an icon, warnings
shown for downloaded files, and finding a word with the desktop's own search. The state of
each point is in [`desktop-matrix.md`](desktop-matrix.md).

## A. Prepare (all systems)

1. Create a new folder on your desktop called `Searchify test`, and in it a folder `Scans ä`.
2. Download these two public-domain sample scans into `Scans ä`:
   - [English letter, 1964](https://github.com/marcelpetrick/SearchifyMyPDF/raw/main/tests/fixtures/real/lbj1964_maddox_memo_typewritten.pdf) — contains the word **Tonkin**
   - [German law gazette, 1950](https://github.com/marcelpetrick/SearchifyMyPDF/raw/main/tests/fixtures/real/bgbl1950_nr5_page1_image_only_de.pdf) — contains the word **Zusammenarbeit**
3. Open one of them and try to select a word with the mouse. It should not work: it is only
   a picture.
4. Open the [releases page](https://github.com/marcelpetrick/SearchifyMyPDF/releases),
   take the newest release and download the file for your system (named in your part below).
   Put it into `Searchify test`, beside the folder `Scans ä`. Note the version number.

**What "converted" means in every test below:** a new file whose name ends in
`_searchable.pdf` lies beside the original, the original is still there, and in the new file
you can select text and find the word named above. After a drop **no window opens** when all
goes well. That is intended. Wait up to a minute.

**Before each new test** delete the `_searchable.pdf` files. Otherwise the program asks
whether it may overwrite them (that question is correct behaviour).

## B. Linux: GNOME (Ubuntu, Fedora Workstation, Debian)

File: `searchify-pdf-…-linux-x86_64`

| # | Do this | Expected |
| --- | --- | --- |
| B1 | Right-click the file → *Properties* → allow *Executable as Program*. Then right-click → *Run as a Program* | The window opens |
| B2 | Tab *About* → **Add to app menu**. Close the window | A message says it was added |
| B3 | Press the Super (Windows) key, type `Searchify` | *Searchify PDF* appears with its icon |
| B4 | Right-click that icon → *Pin to Dash* | The icon stays in the dock |
| B5 | Drag **one PDF** from the file manager onto the icon **in the dock** and let go | Converted. Or: the dock does not accept it — also a valid result, please report it |
| B6 | Drag the **folder** `Scans ä` onto the icon in the dock | Both PDFs converted, or not accepted |
| B7 | In the file manager right-click a PDF → *Open With…* → *Searchify PDF* | Converted |
| B8 | Open the program, drag the folder into its **window**, press *Start* | Both converted, the list shows it |

## C. Linux: KDE Plasma

File: `searchify-pdf-…-linux-x86_64`

| # | Do this | Expected |
| --- | --- | --- |
| C1 | Right-click the file → *Properties* → *Permissions* → allow execution. Double-click it, choose *Execute* if asked | The window opens |
| C2 | Tab *About* → **Add to app menu**. Close the window | A message says it was added |
| C3 | Find *Searchify PDF* in the application menu, right-click → *Pin to Task Manager* | The icon stays in the panel |
| C4 | Drag **one PDF** from Dolphin onto the icon **in the panel** and let go | Converted, or Plasma does something else — report what |
| C5 | Menu → right-click *Searchify PDF* → *Add to Desktop*. Drag the **folder** `Scans ä` onto that desktop icon | Both PDFs converted, or a menu/refusal — report what |
| C6 | In Dolphin right-click a PDF → *Open With* → *Searchify PDF* | Converted |
| C7 | Open the program, drag the folder into its **window**, press *Start* | Both converted, the list shows it |

## D. Windows 10 or 11

File: `searchify-pdf-…-windows-x86_64.exe`

| # | Do this | Expected |
| --- | --- | --- |
| D1 | Double-click the file | Perhaps *Windows protected your PC*: note the wording, then *More info* → *Run anyway*. The window opens, with a black console window beside it |
| D2 | Close both. Drag **one PDF** onto the `.exe` file in Explorer | Converted. The console window closes by itself |
| D3 | Drag the **folder** `Scans ä` onto the `.exe` | Both PDFs converted |
| D4 | Right-click the `.exe` → (*Show more options* →) *Create shortcut*. Move the shortcut to the desktop. Select **both PDFs** and drag them onto the shortcut | Both converted |
| D5 | Look into `Searchify test` after changing something in the tab *Settings* and saving | `searchify-pdf.settings.json` lies beside the `.exe`, not beside the shortcut |
| D6 | Follow [`windows-search.md`](windows-search.md) | You find the copy by the word **Tonkin** |

## E. macOS 15 or newer

File: `searchify-pdf-…-macos-arm64.app.zip` for Apple silicon (M1 or newer),
`searchify-pdf-…-macos-x86_64.app.zip` for Intel. ( → *About This Mac* tells you which.)

| # | Do this | Expected |
| --- | --- | --- |
| E1 | Double-click the zip. Drag *Searchify PDF* **once into another folder**, e.g. `Searchify test` on the desktop. (macOS runs a freshly downloaded app from a hidden read-only place until you move it.) | One icon *Searchify PDF* |
| E2 | Double-click it | macOS blocks it because it is not notarized: note the wording. *System Settings* → *Privacy & Security* → *Open Anyway*. The window opens |
| E3 | Quit. Drag **one PDF** onto the icon in Finder | Converted, no window |
| E4 | Drag **both PDFs together**, then the **folder** `Scans ä`, onto the icon | All converted |
| E5 | Drag *Searchify PDF* into the Dock. Drag a PDF and then the folder onto the **Dock** icon | Converted |
| E6 | Open the program without a file. While it is open, drag a PDF onto its Dock icon | The open window converts it and stays |
| E7 | Change and save something in the tab *Settings* | `searchify-pdf.settings.json` lies **beside** the program |
| E8 | Double-click any PDF | It still opens in your usual PDF program, not in Searchify PDF |
| E9 | After some minutes search in Spotlight for **Tonkin** | The copy is found |

## F. Finish

1. Report the result with the
   [test report form](https://github.com/marcelpetrick/SearchifyMyPDF/issues/new?template=test-report.yml),
   also if everything worked: "it works on X" is exactly what is missing.
2. Clean up: delete the folder `Searchify test`. On Linux also delete
   `~/.local/share/applications/searchify-pdf.desktop` (the menu entry). On Windows and
   macOS nothing else is installed.

## Draft: call for testers

Not published anywhere. The owner decides where and when to post it.

> **Testers wanted: Searchify PDF, a free program that makes scanned PDFs searchable**
>
> Searchify PDF (open source, GPL) recognises the text in scanned PDFs and writes a
> searchable copy beside each original. Everything runs on your own computer, nothing is
> uploaded.
>
> The automatic tests cannot drag a file onto an icon on a real desktop. If you use GNOME,
> KDE Plasma, Windows 10 or 11, or a Mac, 15 minutes of your time would help. You need no
> technical knowledge: there is a step-by-step script with sample files, and a form for the
> result. Please do not use or send private documents.
>
> The Windows and macOS versions are previews without a publisher signature, so your system
> will warn you when you start them.
>
> Script: https://github.com/marcelpetrick/SearchifyMyPDF/blob/main/docs/manual-test-script.md

> **Tester gesucht: Searchify PDF, ein freies Programm, das gescannte PDFs durchsuchbar macht**
>
> Searchify PDF (Open Source, GPL) erkennt den Text in gescannten PDFs und legt neben jedes
> Original eine durchsuchbare Kopie. Alles läuft auf dem eigenen Computer, nichts wird
> hochgeladen.
>
> Automatische Tests können keine Datei auf ein Symbol eines echten Desktops ziehen. Wer
> GNOME, KDE Plasma, Windows 10 oder 11 oder einen Mac nutzt, hilft mit 15 Minuten. Es
> braucht kein Fachwissen: Es gibt eine Schritt-für-Schritt-Anleitung (auf Englisch) mit
> Beispieldateien und ein Formular für das Ergebnis. Bitte keine privaten Dokumente
> verwenden oder schicken.
>
> Die Versionen für Windows und macOS sind Vorschauen ohne Herausgeber-Signatur, das System
> warnt deshalb beim Start.
>
> Anleitung: https://github.com/marcelpetrick/SearchifyMyPDF/blob/main/docs/manual-test-script.md
