# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
"""English/German message catalogs (VISION §6.3).

The processing core only emits reason codes and outcome names; this module turns them
into user-facing text. English is the default; German covers menus, settings, prompts,
errors, progress and summaries. Unknown keys fall back to English, then to the key.
"""

from __future__ import annotations

from searchify_pdf.domain.jobs import Reason
from searchify_pdf.domain.language_detection import NOT_MEASURED, UNCERTAIN, LanguageReport
from searchify_pdf.domain.languages import PackError
from searchify_pdf.domain.settings import UiLanguage
from searchify_pdf.domain.text_quality import TextQuality

EN = UiLanguage.ENGLISH
DE = UiLanguage.GERMAN

MESSAGES: dict[str, dict[UiLanguage, str]] = {
    # --- outcomes -----------------------------------------------------------------------
    "outcome.converted": {EN: "Converted", DE: "Umgewandelt"},
    "outcome.preserved": {EN: "Copied (text kept)", DE: "Kopiert (Text beibehalten)"},
    "outcome.skipped": {EN: "Skipped", DE: "Übersprungen"},
    "outcome.failed": {EN: "Failed", DE: "Fehlgeschlagen"},
    "outcome.cancelled": {EN: "Cancelled", DE: "Abgebrochen"},
    "outcome.action_required": {EN: "Needs a decision", DE: "Entscheidung nötig"},
    # --- states -------------------------------------------------------------------------
    "state.discovered": {EN: "Found", DE: "Gefunden"},
    "state.deciding": {EN: "Checking", DE: "Prüfen"},
    "state.queued": {EN: "Waiting", DE: "Wartet"},
    "state.running": {EN: "Recognizing text…", DE: "Texterkennung läuft…"},
    "state.validating": {EN: "Checking result", DE: "Ergebnis wird geprüft"},
    "state.publishing": {EN: "Saving copy", DE: "Kopie wird gespeichert"},
    "state.finished": {EN: "Done", DE: "Fertig"},
    # --- reasons ------------------------------------------------------------------------
    "reason.ok": {EN: "Searchable copy created", DE: "Durchsuchbare Kopie erstellt"},
    "reason.output_exists": {
        EN: "A searchable copy already exists",
        DE: "Eine durchsuchbare Kopie existiert bereits",
    },
    "reason.user_skipped": {EN: "Skipped by you", DE: "Von Ihnen übersprungen"},
    "reason.generated_copy": {
        EN: "This is a copy made by Searchify PDF",
        DE: "Dies ist eine von Searchify PDF erstellte Kopie",
    },
    "reason.looks_generated": {
        EN: "Name ends like a searchable copy; select the file directly to process it",
        DE: "Name endet wie eine durchsuchbare Kopie; Datei direkt auswählen, um sie zu verarbeiten",
    },
    "reason.encrypted": {
        EN: "This kind of PDF encryption is not supported",
        DE: "Diese Art der PDF-Verschlüsselung wird nicht unterstützt",
    },
    "reason.password_required": {
        EN: "Needs a password: run it in the window or a terminal, or pass --password-file",
        DE: "Benötigt ein Passwort: im Fenster oder Terminal starten oder --password-file angeben",
    },
    "reason.wrong_password": {
        EN: "Wrong password",
        DE: "Falsches Passwort",
    },
    "reason.restricted": {
        EN: "PDF has usage restrictions (owner password); enable "
        "“Also process PDFs with usage restrictions” in Settings",
        DE: "PDF hat Nutzungsbeschränkungen (Besitzerpasswort); in den Einstellungen "
        "„Auch PDFs mit Nutzungsbeschränkungen verarbeiten“ aktivieren",
    },
    "reason.signed": {
        EN: "Digitally signed PDF; a copy would invalidate the signature",
        DE: "Digital signiertes PDF; eine Kopie würde die Signatur ungültig machen",
    },
    "reason.invalid_pdf": {EN: "Not a readable PDF", DE: "Kein lesbares PDF"},
    "reason.unreadable": {EN: "Cannot read this item", DE: "Element kann nicht gelesen werden"},
    "reason.not_found": {EN: "Not found", DE: "Nicht gefunden"},
    "reason.not_pdf": {EN: "Not a PDF file", DE: "Keine PDF-Datei"},
    "reason.symlink": {EN: "Symbolic link skipped", DE: "Symbolische Verknüpfung übersprungen"},
    "reason.destination_alias": {
        EN: "The copy would overwrite the original",
        DE: "Die Kopie würde das Original überschreiben",
    },
    "reason.destination_collision": {
        EN: "Another file would produce the same copy name",
        DE: "Eine andere Datei würde denselben Kopienamen ergeben",
    },
    "reason.destination_symlink": {
        EN: "The copy's location is a symbolic link",
        DE: "Der Speicherort der Kopie ist eine symbolische Verknüpfung",
    },
    "reason.locked": {
        EN: "Another Searchify PDF window is writing this copy",
        DE: "Ein anderes Searchify-PDF-Fenster schreibt diese Kopie",
    },
    "reason.engine_failed": {EN: "Text recognition failed", DE: "Texterkennung fehlgeschlagen"},
    "reason.engine_missing": {
        EN: "Text recognition engine or language data is missing",
        DE: "Texterkennung oder Sprachdaten fehlen",
    },
    "reason.language_missing": {
        EN: "A selected document language is not installed; install or deselect it in Settings",
        DE: "Eine ausgewählte Dokumentsprache ist nicht installiert; in den Einstellungen installieren oder abwählen",
    },
    "reason.language_damaged": {
        EN: "An installed document language is damaged; remove it and install it again",
        DE: "Eine installierte Dokumentsprache ist beschädigt; bitte entfernen und neu installieren",
    },
    "reason.timeout": {
        EN: "Took too long and was stopped",
        DE: "Dauerte zu lange und wurde gestoppt",
    },
    "reason.redo_unsupported": {
        EN: "Replacing the existing text failed; nothing was rasterized and the original is unchanged",
        DE: "Ersetzen des vorhandenen Textes fehlgeschlagen; nichts wurde gerastert, das Original ist unverändert",
    },
    "reason.validation_failed": {
        EN: "The result failed the quality check and was discarded",
        DE: "Das Ergebnis hat die Prüfung nicht bestanden und wurde verworfen",
    },
    "reason.write_failed": {
        EN: "Could not write the copy",
        DE: "Kopie konnte nicht geschrieben werden",
    },
    "reason.disk_full": {EN: "The disk is full", DE: "Der Datenträger ist voll"},
    "reason.permission_denied": {
        EN: "No permission to write here",
        DE: "Keine Schreibberechtigung an diesem Ort",
    },
    "reason.cancelled": {EN: "Cancelled", DE: "Abgebrochen"},
    "reason.ask_noninteractive": {
        EN: "Setting is 'Ask me' but no one can answer; choose an option explicitly",
        DE: "Einstellung ist „Nachfragen“, aber niemand kann antworten; Option ausdrücklich wählen",
    },
    "reason.all_pages_have_text": {
        EN: "Already searchable; copied without changes",
        DE: "Bereits durchsuchbar; unverändert kopiert",
    },
    "reason.deskew_disabled_for_redo": {
        EN: "Straightening was skipped because existing text was replaced",
        DE: "Begradigen wurde übersprungen, weil vorhandener Text ersetzt wurde",
    },
    "reason.existing_text_doubtful": {
        EN: "The kept existing text only partly matches a fresh recognition; replacing it may improve search",
        DE: "Der behaltene Text stimmt nur teilweise mit einer neuen Erkennung überein; Ersetzen kann die Suche verbessern",
    },
    "reason.existing_text_poor": {
        EN: "The kept existing text mostly differs from a fresh recognition; replacing it is recommended",
        DE: "Der behaltene Text weicht größtenteils von einer neuen Erkennung ab; Ersetzen wird empfohlen",
    },
    "quality.good": {
        EN: "A fresh recognition of {checked} page(s) agrees with the existing text on {percent} % of the words: it looks good.",
        DE: "Eine neue Erkennung von {checked} Seite(n) stimmt bei {percent} % der Wörter mit dem vorhandenen Text überein: er wirkt gut.",
    },
    "quality.doubtful": {
        EN: "A fresh recognition of {checked} page(s) agrees with the existing text on only {percent} % of the words: it looks doubtful.",
        DE: "Eine neue Erkennung von {checked} Seite(n) stimmt nur bei {percent} % der Wörter mit dem vorhandenen Text überein: er wirkt zweifelhaft.",
    },
    "quality.poor": {
        EN: "A fresh recognition of {checked} page(s) agrees with the existing text on only {percent} % of the words: it looks poor, replacing it is recommended.",
        DE: "Eine neue Erkennung von {checked} Seite(n) stimmt nur bei {percent} % der Wörter mit dem vorhandenen Text überein: er wirkt schlecht, Ersetzen wird empfohlen.",
    },
    "quality.unknown": {
        EN: "The quality of the existing text could not be checked (too little readable text on the sampled pages).",
        DE: "Die Qualität des vorhandenen Texts konnte nicht geprüft werden (zu wenig lesbarer Text auf den geprüften Seiten).",
    },
    "check.no_text": {EN: "no existing text", DE: "kein vorhandener Text"},
    "check.line": {
        EN: "text on {text_pages} of {pages} page(s). {quality}",
        DE: "Text auf {text_pages} von {pages} Seite(n). {quality}",
    },
    # --- application/UI -----------------------------------------------------------------
    "app.tagline": {EN: "Make scanned PDFs searchable.", DE: "Gescannte PDFs durchsuchbar machen."},
    "tab.convert": {EN: "Convert", DE: "Umwandeln"},
    "tab.settings": {EN: "Settings", DE: "Einstellungen"},
    "tab.statistics": {EN: "Statistics", DE: "Statistik"},
    "tab.about": {EN: "About", DE: "Über"},
    "drop.hint": {
        EN: "Drop PDFs or folders here — or use the buttons below",
        DE: "PDFs oder Ordner hier ablegen — oder die Schaltflächen unten verwenden",
    },
    "drop.subhint": {
        EN: "Folders include all subfolders. Copies are saved next to each original.",
        DE: "Ordner schließen alle Unterordner ein. Kopien werden neben dem Original gespeichert.",
    },
    "button.add_files": {EN: "Add PDFs…", DE: "PDFs hinzufügen…"},
    "button.add_folder": {EN: "Add folder…", DE: "Ordner hinzufügen…"},
    "button.clear": {EN: "Clear list", DE: "Liste leeren"},
    "button.start": {EN: "Start", DE: "Starten"},
    "button.cancel": {EN: "Cancel", DE: "Abbrechen"},
    "button.open_folder": {EN: "Open folder", DE: "Ordner öffnen"},
    "button.save": {EN: "Save settings", DE: "Einstellungen speichern"},
    "button.revert": {EN: "Revert", DE: "Zurücksetzen"},
    "button.reset_stats": {EN: "Delete statistics", DE: "Statistik löschen"},
    "button.install_launcher": {EN: "Add to app menu", DE: "Zum Anwendungsmenü hinzufügen"},
    "button.check_update": {EN: "Check for updates", DE: "Nach Updates suchen"},
    "column.file": {EN: "File", DE: "Datei"},
    "column.folder": {EN: "Folder", DE: "Ordner"},
    "column.status": {EN: "Status", DE: "Status"},
    "column.details": {EN: "Details", DE: "Details"},
    "dialog.pick_files": {EN: "Choose PDFs", DE: "PDFs auswählen"},
    "dialog.pick_folder": {EN: "Choose a folder", DE: "Ordner auswählen"},
    "sandbox.worker": {EN: "OCR worker: {layer}", DE: "OCR-Prozess: {layer}"},
    "sandbox.service": {EN: "PDF service: {layer}", DE: "PDF-Dienst: {layer}"},
    "sandbox.note": {EN: "Reason: {note}", DE: "Grund: {note}"},
    "progress.idle": {EN: "Ready.", DE: "Bereit."},
    "progress.running": {
        EN: "{done} of {total} done · {workers} at a time",
        DE: "{done} von {total} fertig · {workers} gleichzeitig",
    },
    "progress.cancelling": {EN: "Cancelling…", DE: "Wird abgebrochen…"},
    "summary.title": {EN: "Finished", DE: "Abgeschlossen"},
    "summary.line": {
        EN: "{converted} converted · {preserved} copied · {skipped} skipped · {failed} failed · {cancelled} cancelled · {action_required} need a decision",
        DE: "{converted} umgewandelt · {preserved} kopiert · {skipped} übersprungen · {failed} fehlgeschlagen · {cancelled} abgebrochen · {action_required} brauchen eine Entscheidung",
    },
    "summary.omitted": {
        EN: "{count} item(s) not processed",
        DE: "{count} Element(e) nicht verarbeitet",
    },
    "summary.time": {EN: "Time: {seconds:.1f} s", DE: "Dauer: {seconds:.1f} s"},
    "summary.nothing": {EN: "No PDFs found.", DE: "Keine PDFs gefunden."},
    "summary.queued": {
        EN: "{count} more item(s) added during the run are queued — press Start.",
        DE: "{count} weitere(s) Element(e) wurden während des Laufs hinzugefügt — Start drücken.",
    },
    "summary.stats_error": {
        EN: "Statistics could not be saved: {error}",
        DE: "Statistik konnte nicht gespeichert werden: {error}",
    },
    # --- prompts ------------------------------------------------------------------------
    "ask.output.title": {EN: "Copy already exists", DE: "Kopie existiert bereits"},
    "ask.output.text": {
        EN: "“{name}” already exists.\nReplace it with a new searchable copy?",
        DE: "„{name}“ existiert bereits.\nDurch eine neue durchsuchbare Kopie ersetzen?",
    },
    "ask.text.title": {EN: "PDF already contains text", DE: "PDF enthält bereits Text"},
    "ask.text.text": {
        EN: "“{name}” already has text on {text_pages} of {pages} page(s).\nReplace the existing recognized text? (No keeps it and only adds text to image-only pages.)",
        DE: "„{name}“ hat bereits Text auf {text_pages} von {pages} Seite(n).\nVorhandenen erkannten Text ersetzen? (Nein behält ihn und ergänzt nur Seiten ohne Text.)",
    },
    "ask.password.title": {EN: "Password required", DE: "Passwort erforderlich"},
    "ask.password.text": {
        EN: "“{name}” is password-protected.\nEnter its password to make a searchable copy. "
        "The copy is protected with the same password.",
        DE: "„{name}“ ist passwortgeschützt.\nPasswort eingeben, um eine durchsuchbare Kopie "
        "zu erstellen. Die Kopie wird mit demselben Passwort geschützt.",
    },
    "ask.password.retry": {
        EN: "Wrong password for “{name}”. Try again.",
        DE: "Falsches Passwort für „{name}“. Bitte erneut versuchen.",
    },
    "ask.password.prompt": {
        EN: "Password (empty: skip this PDF, Ctrl+D: cancel all): ",
        DE: "Passwort (leer: dieses PDF überspringen, Strg+D: alles abbrechen): ",
    },
    "ask.password.ok": {EN: "Unlock", DE: "Entsperren"},
    "ask.apply_all": {
        EN: "Apply to the rest of this batch",
        DE: "Für den Rest dieses Durchlaufs übernehmen",
    },
    "ask.yes_replace": {EN: "Replace", DE: "Ersetzen"},
    "ask.no_skip": {EN: "Skip", DE: "Überspringen"},
    "ask.no_keep": {EN: "Keep existing text", DE: "Vorhandenen Text behalten"},
    "ask.cancel_all": {EN: "Cancel all", DE: "Alles abbrechen"},
    "close.title": {EN: "Unsaved settings", DE: "Nicht gespeicherte Einstellungen"},
    "close.text": {
        EN: "You changed settings without saving. Save them before closing?",
        DE: "Sie haben Einstellungen geändert, ohne zu speichern. Vor dem Schließen speichern?",
    },
    "close.running": {
        EN: "Conversion is still running. Cancel it and quit?",
        DE: "Die Umwandlung läuft noch. Abbrechen und beenden?",
    },
    # --- settings -----------------------------------------------------------------------
    "settings.group.recognition": {EN: "Text recognition", DE: "Texterkennung"},
    "settings.group.files": {EN: "Files", DE: "Dateien"},
    "settings.group.performance": {EN: "Performance", DE: "Leistung"},
    "settings.group.appearance": {EN: "Appearance & privacy", DE: "Darstellung & Datenschutz"},
    "settings.languages": {EN: "Document languages", DE: "Dokumentsprachen"},
    "settings.languages.hint": {
        EN: "Languages the documents are written in (not the app language).",
        DE: "Sprachen, in denen die Dokumente geschrieben sind (nicht die App-Sprache).",
    },
    "lang.eng": {EN: "English", DE: "Englisch"},
    "lang.deu": {EN: "German", DE: "Deutsch"},
    "lang.fra": {EN: "French", DE: "Französisch"},
    "lang.ita": {EN: "Italian", DE: "Italienisch"},
    "lang.spa": {EN: "Spanish", DE: "Spanisch"},
    "lang.por": {EN: "Portuguese", DE: "Portugiesisch"},
    "lang.nld": {EN: "Dutch", DE: "Niederländisch"},
    "lang.pol": {EN: "Polish", DE: "Polnisch"},
    "lang.ces": {EN: "Czech", DE: "Tschechisch"},
    "lang.slk": {EN: "Slovak", DE: "Slowakisch"},
    "lang.hun": {EN: "Hungarian", DE: "Ungarisch"},
    "lang.ron": {EN: "Romanian", DE: "Rumänisch"},
    "lang.swe": {EN: "Swedish", DE: "Schwedisch"},
    "lang.dan": {EN: "Danish", DE: "Dänisch"},
    "lang.nor": {EN: "Norwegian", DE: "Norwegisch"},
    "lang.fin": {EN: "Finnish", DE: "Finnisch"},
    "lang.hrv": {EN: "Croatian", DE: "Kroatisch"},
    "lang.slv": {EN: "Slovenian", DE: "Slowenisch"},
    "lang.est": {EN: "Estonian", DE: "Estnisch"},
    "lang.lav": {EN: "Latvian", DE: "Lettisch"},
    "lang.lit": {EN: "Lithuanian", DE: "Litauisch"},
    "lang.tur": {EN: "Turkish", DE: "Türkisch"},
    "lang.rus": {EN: "Russian", DE: "Russisch"},
    "lang.ukr": {EN: "Ukrainian", DE: "Ukrainisch"},
    "lang.bul": {EN: "Bulgarian", DE: "Bulgarisch"},
    "lang.srp": {EN: "Serbian (Cyrillic)", DE: "Serbisch (kyrillisch)"},
    "lang.ell": {EN: "Greek", DE: "Griechisch"},
    "lang.ara": {EN: "Arabic", DE: "Arabisch"},
    "lang.heb": {EN: "Hebrew", DE: "Hebräisch"},
    "lang.hin": {EN: "Hindi", DE: "Hindi"},
    "lang.chi_sim": {EN: "Chinese (simplified)", DE: "Chinesisch (vereinfacht)"},
    "lang.chi_tra": {EN: "Chinese (traditional)", DE: "Chinesisch (traditionell)"},
    "lang.jpn": {EN: "Japanese", DE: "Japanisch"},
    "lang.kor": {EN: "Korean", DE: "Koreanisch"},
    "settings.deskew": {EN: "Straighten tilted pages", DE: "Schiefe Seiten begradigen"},
    "settings.rotate": {EN: "Fix upside-down or sideways pages", DE: "Gedrehte Seiten aufrichten"},
    "settings.detect_languages": {
        EN: "Report the language of each page (information only, recognition stays the same)",
        DE: "Sprache jeder Seite melden (nur zur Information, die Erkennung bleibt gleich)",
    },
    "pages.languages": {EN: "Page languages: {counts}", DE: "Seitensprachen: {counts}"},
    "pages.uncertain": {EN: "uncertain", DE: "unsicher"},
    "pages.not_measured": {EN: "not measured", DE: "nicht gemessen"},
    "pages.not_installed": {
        EN: "Some pages look like {names}. This language is not installed; installing and selecting it may improve the result",
        DE: "Einige Seiten sehen nach {names} aus. Diese Sprache ist nicht installiert; installieren und auswählen kann das Ergebnis verbessern",
    },
    "pages.not_selected": {
        EN: "Some pages look like {names}. This language is installed but not selected; selecting it may improve the result",
        DE: "Einige Seiten sehen nach {names} aus. Diese Sprache ist installiert, aber nicht ausgewählt; auswählen kann das Ergebnis verbessern",
    },
    "settings.existing_text": {
        EN: "If a PDF already has text",
        DE: "Wenn ein PDF bereits Text hat",
    },
    "policy.text.never_replace": {
        EN: "Keep existing text (only add missing text)",
        DE: "Vorhandenen Text behalten (nur fehlenden ergänzen)",
    },
    "policy.text.ask": {EN: "Ask me", DE: "Nachfragen"},
    "policy.text.always_replace": {
        EN: "Always replace existing OCR text",
        DE: "Vorhandenen OCR-Text immer ersetzen",
    },
    "settings.show_window_on_drop": {
        EN: "Show this window when PDFs or folders are dropped onto the app (otherwise they are processed in the background)",
        DE: "Dieses Fenster anzeigen, wenn PDFs oder Ordner auf die App gezogen werden (sonst im Hintergrund verarbeiten)",
    },
    "settings.cross_check": {
        EN: "Before asking about existing text, compare up to 3 pages with a fresh recognition",
        DE: "Vor der Frage nach vorhandenem Text bis zu 3 Seiten mit einer neuen Erkennung vergleichen",
    },
    "settings.restricted": {
        EN: "Also process PDFs with usage restrictions (the copy keeps them)",
        DE: "Auch PDFs mit Nutzungsbeschränkungen verarbeiten (die Kopie behält sie)",
    },
    "settings.existing_output": {
        EN: "If the searchable copy already exists",
        DE: "Wenn die durchsuchbare Kopie schon existiert",
    },
    "policy.output.overwrite": {EN: "Overwrite", DE: "Überschreiben"},
    "policy.output.ask": {EN: "Ask me", DE: "Nachfragen"},
    "policy.output.never_overwrite": {
        EN: "Never overwrite (skip)",
        DE: "Nie überschreiben (überspringen)",
    },
    "settings.suffix": {EN: "Name ending for copies", DE: "Namensendung der Kopien"},
    "settings.suffix.example": {EN: "Example: {example}", DE: "Beispiel: {example}"},
    "settings.workers": {EN: "Documents at the same time", DE: "Dokumente gleichzeitig"},
    "workers.auto": {EN: "Automatic", DE: "Automatisch"},
    "workers.sequential": {EN: "One after another", DE: "Nacheinander"},
    "workers.fixed": {EN: "Fixed number", DE: "Feste Anzahl"},
    "settings.workers.auto_hint": {
        EN: "Automatic currently means {count} on this computer.",
        DE: "Automatisch bedeutet auf diesem Computer derzeit {count}.",
    },
    "settings.statistics": {
        EN: "Keep local usage statistics (never sent anywhere)",
        DE: "Lokale Nutzungsstatistik führen (wird nie versendet)",
    },
    "settings.theme": {EN: "Theme", DE: "Farbschema"},
    "theme.system": {EN: "Follow system", DE: "Wie System"},
    "theme.light": {EN: "Light", DE: "Hell"},
    "theme.dark": {EN: "Dark", DE: "Dunkel"},
    "settings.ui_language": {EN: "App language", DE: "App-Sprache"},
    "settings.file": {EN: "Settings file: {path}", DE: "Einstellungsdatei: {path}"},
    "settings.saved": {EN: "Settings saved.", DE: "Einstellungen gespeichert."},
    "settings.unsaved": {EN: "Unsaved changes", DE: "Ungespeicherte Änderungen"},
    "settings.invalid": {EN: "Invalid value: {detail}", DE: "Ungültiger Wert: {detail}"},
    "settings.malformed": {
        EN: "The settings file could not be read ({error}); defaults are in use. Saving keeps a backup of the old file.",
        DE: "Die Einstellungsdatei konnte nicht gelesen werden ({error}); Standardwerte sind aktiv. Beim Speichern wird eine Sicherung der alten Datei behalten.",
    },
    "settings.readonly": {
        EN: "Settings cannot be saved next to the app ({folder}). Move Searchify PDF to a folder you can write to, e.g. your home folder, and start it from there, or choose to store the settings in your user profile.",
        DE: "Einstellungen können nicht neben der App gespeichert werden ({folder}). Verschieben Sie Searchify PDF in einen beschreibbaren Ordner, z. B. Ihren Benutzerordner, und starten Sie es dort, oder speichern Sie die Einstellungen in Ihrem Benutzerprofil.",
    },
    "settings.profile.in_use": {
        EN: "Settings are stored in your user profile ({folder}), as you chose. They no longer travel with the app; a settings file next to the app would take precedence.",
        DE: "Die Einstellungen liegen wie gewählt in Ihrem Benutzerprofil ({folder}). Sie wandern nicht mehr mit der App; eine Einstellungsdatei neben der App hätte Vorrang.",
    },
    "button.to_profile": {
        EN: "Store settings in my user profile",
        DE: "Einstellungen im Benutzerprofil speichern",
    },
    "button.to_portable": {
        EN: "Store settings next to the app again",
        DE: "Einstellungen wieder neben der App speichern",
    },
    "ask.to_profile": {
        EN: "Store the settings in your user profile ({folder})?\n\nThey will then no longer travel with the app. A settings file next to the app always takes precedence, so you can switch back at any time.",
        DE: "Einstellungen in Ihrem Benutzerprofil speichern ({folder})?\n\nSie wandern dann nicht mehr mit der App. Eine Einstellungsdatei neben der App hat immer Vorrang, Sie können also jederzeit zurückwechseln.",
    },
    "ask.to_portable": {
        EN: "Store the settings next to the app again ({folder})? From then on they travel with the app; the copy in your user profile is no longer used.",
        DE: "Einstellungen wieder neben der App speichern ({folder})? Sie wandern dann wieder mit der App; die Kopie im Benutzerprofil wird nicht mehr verwendet.",
    },
    "settings.profile.stored": {
        EN: "Settings stored in your user profile: {folder}",
        DE: "Einstellungen im Benutzerprofil gespeichert: {folder}",
    },
    "settings.profile.shadowed": {
        EN: "Note: the settings file next to the app ({folder}) takes precedence. Remove it to use the profile settings.",
        DE: "Hinweis: Die Einstellungsdatei neben der App ({folder}) hat Vorrang. Entfernen Sie sie, um die Profil-Einstellungen zu verwenden.",
    },
    "settings.profile.overridden": {
        EN: "{variable} is set, so settings are read from that folder and the user profile is not used.",
        DE: "{variable} ist gesetzt, daher werden die Einstellungen aus diesem Ordner gelesen und das Benutzerprofil wird nicht verwendet.",
    },
    "settings.save_failed": {
        EN: "Saving failed ({code}). Your changes are still here; the previous settings file is unchanged.",
        DE: "Speichern fehlgeschlagen ({code}). Ihre Änderungen sind noch da; die bisherige Einstellungsdatei ist unverändert.",
    },
    "settings.stale": {
        EN: "The settings file was changed by another window. Reload it (your changes are lost) or overwrite it with your changes?",
        DE: "Die Einstellungsdatei wurde von einem anderen Fenster geändert. Neu laden (Ihre Änderungen gehen verloren) oder mit Ihren Änderungen überschreiben?",
    },
    "settings.reload": {EN: "Reload", DE: "Neu laden"},
    "settings.overwrite": {EN: "Overwrite", DE: "Überschreiben"},
    # --- language packs (ADR 0018) --------------------------------------------------------
    "lang.not_installed": {EN: "{name} (not installed)", DE: "{name} (nicht installiert)"},
    "button.manage_languages": {EN: "More languages…", DE: "Weitere Sprachen…"},
    "pack.title": {EN: "Document languages", DE: "Dokumentsprachen"},
    "pack.hint": {
        EN: "Languages are downloaded from github.com only when you press Install. Without internet access, download a tessdata_fast 4.1.0 file elsewhere and install it from the file. Folder: {folder}",
        DE: "Sprachen werden nur dann von github.com geladen, wenn Sie auf Installieren drücken. Ohne Internetzugang laden Sie eine Datei aus tessdata_fast 4.1.0 anderswo herunter und installieren sie aus der Datei. Ordner: {folder}",
    },
    "pack.no_catalog": {
        EN: "This build has no list of additional languages.",
        DE: "Dieser Build enthält keine Liste zusätzlicher Sprachen.",
    },
    "pack.column.language": {EN: "Language", DE: "Sprache"},
    "pack.column.code": {EN: "Code", DE: "Kürzel"},
    "pack.column.size": {EN: "Size", DE: "Größe"},
    "pack.column.status": {EN: "Status", DE: "Status"},
    "pack.size": {EN: "{megabytes:.1f} MB", DE: "{megabytes:.1f} MB"},
    "pack.status.builtin": {EN: "built in", DE: "enthalten"},
    "pack.status.installed": {EN: "installed", DE: "installiert"},
    "pack.status.available": {EN: "not installed", DE: "nicht installiert"},
    "pack.button.install": {EN: "Install", DE: "Installieren"},
    "pack.button.file": {EN: "Install from file…", DE: "Aus Datei installieren…"},
    "pack.button.remove": {EN: "Remove", DE: "Entfernen"},
    "pack.button.close": {EN: "Close", DE: "Schließen"},
    "pack.pick_file": {EN: "Choose a language file", DE: "Sprachdatei auswählen"},
    "pack.downloading": {EN: "Downloading {name}…", DE: "{name} wird geladen…"},
    "pack.installed": {
        EN: "{name} is installed. Select it in the settings or with --languages to use it.",
        DE: "{name} ist installiert. Zum Verwenden in den Einstellungen oder mit --languages auswählen.",
    },
    "pack.removed": {EN: "{name} was removed.", DE: "{name} wurde entfernt."},
    "pack.move_failed": {
        EN: "The installed languages could not be moved along: {error}",
        DE: "Die installierten Sprachen konnten nicht mitgenommen werden: {error}",
    },
    "pack.error.unknown_language": {
        EN: "“{detail}” is not in the list of installable languages.",
        DE: "„{detail}“ ist nicht in der Liste der installierbaren Sprachen.",
    },
    "pack.error.built_in": {
        EN: "“{detail}” is built in and needs no language pack.",
        DE: "„{detail}“ ist bereits enthalten und braucht kein Sprachpaket.",
    },
    "pack.error.unknown_file": {
        EN: "“{detail}” was rejected: it is not one of the listed tessdata_fast 4.1.0 language files, or it is damaged.",
        DE: "„{detail}“ wurde abgelehnt: Es ist keine der aufgeführten Sprachdateien aus tessdata_fast 4.1.0, oder sie ist beschädigt.",
    },
    "pack.error.checksum_mismatch": {
        EN: "The data for “{detail}” does not match its checksum and was not used.",
        DE: "Die Daten für „{detail}“ stimmen nicht mit der Prüfsumme überein und wurden nicht verwendet.",
    },
    "pack.error.not_installed": {
        EN: "“{detail}” is not installed.",
        DE: "„{detail}“ ist nicht installiert.",
    },
    "pack.error.download_failed": {
        EN: "The download failed: {detail}",
        DE: "Das Herunterladen ist fehlgeschlagen: {detail}",
    },
    "pack.error.cancelled": {
        EN: "Cancelled; nothing was changed.",
        DE: "Abgebrochen; nichts wurde geändert.",
    },
    "pack.error.unreadable": {
        EN: "The file cannot be read: {detail}",
        DE: "Die Datei kann nicht gelesen werden: {detail}",
    },
    "pack.error.read_only": {
        EN: "Languages cannot be stored here ({detail}). Move Searchify PDF to a folder you can write to, or store the settings in your user profile; languages are kept beside the settings.",
        DE: "Sprachen können hier nicht gespeichert werden ({detail}). Verschieben Sie Searchify PDF in einen beschreibbaren Ordner, oder speichern Sie die Einstellungen in Ihrem Benutzerprofil; Sprachen liegen neben den Einstellungen.",
    },
    "pack.error.permission_denied": {
        EN: "Languages cannot be stored here ({detail}). Move Searchify PDF to a folder you can write to, or store the settings in your user profile; languages are kept beside the settings.",
        DE: "Sprachen können hier nicht gespeichert werden ({detail}). Verschieben Sie Searchify PDF in einen beschreibbaren Ordner, oder speichern Sie die Einstellungen in Ihrem Benutzerprofil; Sprachen liegen neben den Einstellungen.",
    },
    "pack.error.disk_full": {
        EN: "The disk is full ({detail}).",
        DE: "Der Datenträger ist voll ({detail}).",
    },
    "pack.error.write_failed": {
        EN: "The language folder cannot be changed ({detail}).",
        DE: "Der Sprachordner kann nicht geändert werden ({detail}).",
    },
    # --- statistics ---------------------------------------------------------------------
    "stats.disabled": {
        EN: "Statistics are off. Turn them on in Settings to keep local counts and timings.",
        DE: "Statistik ist aus. In den Einstellungen einschalten, um lokale Zählungen und Zeiten zu führen.",
    },
    "stats.documents": {EN: "Documents", DE: "Dokumente"},
    "stats.pages": {EN: "Pages", DE: "Seiten"},
    "stats.timing": {EN: "Timing", DE: "Zeiten"},
    "stats.languages": {EN: "Configured languages", DE: "Eingestellte Sprachen"},
    "stats.detected": {EN: "Detected languages (pages)", DE: "Erkannte Sprachen (Seiten)"},
    "stats.per_document": {
        EN: "Per document: {count} measured · mean {mean:.1f} s · median {median:.1f} s · total {total:.1f} s",
        DE: "Pro Dokument: {count} gemessen · Mittel {mean:.1f} s · Median {median:.1f} s · Summe {total:.1f} s",
    },
    "stats.per_page": {
        EN: "Per page (estimate: document time ÷ OCR pages, not measured): mean {mean:.2f} s · median {median:.2f} s",
        DE: "Pro Seite (Schätzung: Dokumentzeit ÷ OCR-Seiten, nicht gemessen): Mittel {mean:.2f} s · Median {median:.2f} s",
    },
    "stats.unavailable": {EN: "unavailable", DE: "nicht verfügbar"},
    "stats.reset_confirm": {
        EN: "Delete all local statistics?",
        DE: "Alle lokalen Statistiken löschen?",
    },
    # --- about --------------------------------------------------------------------------
    "about.text": {
        EN: "Searchify PDF {version}\nOCR runs locally on this computer; documents are never uploaded.\nLicense: GPL-3.0-or-later.",
        DE: "Searchify PDF {version}\nDie Texterkennung läuft lokal auf diesem Computer; Dokumente werden nie hochgeladen.\nLizenz: GPL-3.0-or-later.",
    },
    "about.components": {
        EN: "Bundled components and licenses",
        DE: "Enthaltene Komponenten und Lizenzen",
    },
    "about.engine": {EN: "Engine: {engine}", DE: "Engine: {engine}"},
    "launcher.installed": {
        EN: "Added to the app menu. You can now drop PDFs or folders onto the Searchify PDF launcher.",
        DE: "Zum Anwendungsmenü hinzugefügt. Sie können jetzt PDFs oder Ordner auf den Searchify-PDF-Starter ziehen.",
    },
    "background.attention": {
        EN: "Searchify PDF finished, but some PDFs need your attention:\n\n{summary}\n\nShow the window with the details?",
        DE: "Searchify PDF ist fertig, aber einige PDFs brauchen Ihre Aufmerksamkeit:\n\n{summary}\n\nFenster mit den Details anzeigen?",
    },
    "update.checking": {EN: "Checking…", DE: "Wird geprüft…"},
    "update.newer": {
        EN: "Searchify PDF {latest} is available (you have {current}).\n\nOpen the download page in your browser?",
        DE: "Searchify PDF {latest} ist verfügbar (installiert: {current}).\n\nDownload-Seite im Browser öffnen?",
    },
    "update.current": {
        EN: "Searchify PDF {version} is the latest version.",
        DE: "Searchify PDF {version} ist die neueste Version.",
    },
    "update.failed": {
        EN: "Could not check for updates: {error}",
        DE: "Die Suche nach Updates ist fehlgeschlagen: {error}",
    },
    "update.cli.newer": {
        EN: "Searchify PDF {latest} is available (you have {current}): {url}",
        DE: "Searchify PDF {latest} ist verfügbar (installiert: {current}): {url}",
    },
    # --- self-update (ADR 0019) ---------------------------------------------------------
    "update.offer": {
        EN: "Searchify PDF {latest} is available (you have {current}).\n\nDownload, verify and install it now? Searchify PDF then restarts. Your settings are kept.",
        DE: "Searchify PDF {latest} ist verfügbar (installiert: {current}).\n\nJetzt herunterladen, prüfen und installieren? Searchify PDF startet danach neu. Ihre Einstellungen bleiben erhalten.",
    },
    "update.downloading": {
        EN: "Downloading and verifying Searchify PDF {latest}…",
        DE: "Searchify PDF {latest} wird heruntergeladen und geprüft…",
    },
    "update.installing": {
        EN: "Installing and starting the new version…",
        DE: "Die neue Version wird installiert und gestartet…",
    },
    "update.stopped": {
        EN: "{problem}\n\nOpen the download page in your browser?",
        DE: "{problem}\n\nDownload-Seite im Browser öffnen?",
    },
    "update.cli.confirm": {
        EN: "Download, verify and install {latest} now? [y/N]: ",
        DE: "{latest} jetzt herunterladen, prüfen und installieren? [j/N]: ",
    },
    "update.cli.needs_terminal": {
        EN: "Installing an update needs your confirmation on a terminal.",
        DE: "Die Installation eines Updates muss im Terminal bestätigt werden.",
    },
    "update.cli.downloading": {
        EN: "Downloading and verifying {latest}…",
        DE: "{latest} wird heruntergeladen und geprüft…",
    },
    "update.cli.installed": {
        EN: "Searchify PDF {latest} is installed. The next start uses it.",
        DE: "Searchify PDF {latest} ist installiert und wird ab dem nächsten Start verwendet.",
    },
    "update.problem.not_configured": {
        EN: "This build cannot install updates itself. Please use the download page.",
        DE: "Diese Version kann Updates nicht selbst installieren. Bitte die Download-Seite verwenden.",
    },
    "update.problem.not_packaged": {
        EN: "Only the downloadable executable can update itself. Update this installation the way you installed it.",
        DE: "Nur das heruntergeladene Programm kann sich selbst aktualisieren. Aktualisieren Sie diese Installation so, wie Sie sie installiert haben.",
    },
    "update.problem.unsupported_platform": {
        EN: "Updates cannot be installed automatically on this system. Please use the download page.",
        DE: "Auf diesem System können Updates nicht automatisch installiert werden. Bitte die Download-Seite verwenden.",
    },
    "update.problem.folder_not_writable": {
        EN: "The app folder is read-only, so the update cannot be installed there.",
        DE: "Der Programmordner ist schreibgeschützt; das Update kann dort nicht installiert werden.",
    },
    "update.problem.busy": {
        EN: "PDFs are being processed. Update when they are finished.",
        DE: "Es werden gerade PDFs verarbeitet. Bitte danach aktualisieren.",
    },
    "update.problem.in_progress": {
        EN: "Another Searchify PDF is already installing an update.",
        DE: "Ein anderes Searchify PDF installiert bereits ein Update.",
    },
    "update.problem.other_instance": {
        EN: "Searchify PDF is running more than once. Close the other windows and commands, then try again.",
        DE: "Searchify PDF läuft mehrfach. Schließen Sie die anderen Fenster und Befehle und versuchen Sie es erneut.",
    },
    "update.problem.cancelled": {
        EN: "Update cancelled. Nothing was changed.",
        DE: "Update abgebrochen. Es wurde nichts geändert.",
    },
    "update.problem.not_newer": {
        EN: "The offered version is not newer than the installed one. Nothing was changed.",
        DE: "Die angebotene Version ist nicht neuer als die installierte. Es wurde nichts geändert.",
    },
    "update.problem.download_failed": {
        EN: "The download failed. Nothing was changed.",
        DE: "Der Download ist fehlgeschlagen. Es wurde nichts geändert.",
    },
    "update.problem.bad_signature": {
        EN: "The signature of the update is not valid. The download was rejected and nothing was changed.",
        DE: "Die Signatur des Updates ist ungültig. Der Download wurde verworfen, es wurde nichts geändert.",
    },
    "update.problem.not_in_release": {
        EN: "The signed file list does not contain this version for your system. Nothing was changed.",
        DE: "Die signierte Dateiliste enthält diese Version für Ihr System nicht. Es wurde nichts geändert.",
    },
    "update.problem.bad_checksum": {
        EN: "The downloaded file is damaged or was altered. It was deleted and nothing was changed.",
        DE: "Die heruntergeladene Datei ist beschädigt oder wurde verändert. Sie wurde gelöscht, es wurde nichts geändert.",
    },
    "update.problem.disk_full": {
        EN: "There is not enough free disk space for the update. Nothing was changed.",
        DE: "Für das Update ist nicht genug Speicherplatz frei. Es wurde nichts geändert.",
    },
    "update.problem.write_failed": {
        EN: "The update could not be written to the app folder. The installed version was kept.",
        DE: "Das Update konnte nicht in den Programmordner geschrieben werden. Die installierte Version wurde beibehalten.",
    },
    "update.problem.rolled_back": {
        EN: "The new version did not start. The previous version was restored.",
        DE: "Die neue Version ist nicht gestartet. Die vorherige Version wurde wiederhergestellt.",
    },
    "update.problem.unconfirmed": {
        EN: "The new version is installed but has not reported a successful start yet. Close this window. If the new version does not work, start the file ending in “.before-update” to go back.",
        DE: "Die neue Version ist installiert, hat aber noch keinen erfolgreichen Start gemeldet. Schließen Sie dieses Fenster. Falls die neue Version nicht funktioniert, starten Sie die Datei mit der Endung „.before-update“, um zurückzukehren.",
    },
    "update.problem.rollback_failed": {
        EN: "The new version did not start and the previous one could not be restored automatically. Start the file ending in “.before-update” to go back.",
        DE: "Die neue Version ist nicht gestartet und die vorherige konnte nicht automatisch wiederhergestellt werden. Starten Sie die Datei mit der Endung „.before-update“, um zurückzukehren.",
    },
    "launcher.failed": {
        EN: "Could not add launcher: {error}",
        DE: "Starter konnte nicht hinzugefügt werden: {error}",
    },
}


def tr(key: str, language: UiLanguage = EN, /, **values: object) -> str:
    """Translate ``key`` and format it with ``values``."""
    entry = MESSAGES.get(key)
    text = key if entry is None else entry.get(language) or entry[EN]
    return text.format(**values) if values else text


def language_name(code: str, language: UiLanguage = EN) -> str:
    """The name of an OCR language; the code itself for one without a translation."""
    key = f"lang.{code}"
    return tr(key, language) if key in MESSAGES else code


def page_value_name(value: str, language: UiLanguage = EN) -> str:
    """A detected language, or "uncertain" / "not measured"."""
    if value in (UNCERTAIN, NOT_MEASURED):
        return tr(f"pages.{value}", language)
    return language_name(value, language)


def language_report_lines(report: LanguageReport, language: UiLanguage = EN) -> list[str]:
    """Page languages of a document or batch and what to do about them; empty when off."""
    if not report.pages:
        return []
    counts = {**report.languages}
    counts.update({v: report.count(v) for v in (UNCERTAIN, NOT_MEASURED) if report.count(v)})
    text = ", ".join(f"{page_value_name(v, language)} {n}" for v, n in counts.items())
    lines = [tr("pages.languages", language, counts=text)]
    hints = {"pages.not_installed": report.not_installed, "pages.not_selected": report.not_selected}
    for key, codes in hints.items():
        lines += [tr(key, language, names=language_name(code, language)) for code in codes]
    return lines


def reason_text(reason: Reason, detail: str, language: UiLanguage = EN) -> str:
    """The message for a result; language problems also name the languages."""
    text = tr(f"reason.{reason.value}", language)
    if detail and reason in {Reason.LANGUAGE_MISSING, Reason.LANGUAGE_DAMAGED}:
        names = ", ".join(language_name(code, language) for code in detail.split("+"))
        return f"{text}: {names}"
    return text


def pack_error_text(error: PackError, language: UiLanguage = EN) -> str:
    """The message for a failed language pack action."""
    name = language_name(error.detail, language)
    return tr(f"pack.error.{error.code}", language, detail=name)


def quality_text(quality: TextQuality, language: UiLanguage = EN) -> str:
    """One sentence describing a text cross-check result (#6)."""
    return tr(
        f"quality.{quality.verdict.value}",
        language,
        checked=quality.pages_checked,
        percent=quality.percent,
    )
