# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/2.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The "Kontakte" section of "Drei Spalten" now lists the local phonebook as rows (avatar with
  initials, name, first number in monospace plus "+n" for more numbers, "Telefonbuch" tag), sorted
  by name, with a "Kontakte durchsuchen" field (matches name and number) and an accent "Neuer
  Kontakt" button. Selecting a row or "Neuer Kontakt" opens the contact form in the right pane
  ("Kontakt bearbeiten" / "Neuer Kontakt", number rows with type and remove button, notes, save,
  cancel and delete with confirmation) instead of a dialog. The form is one reusable widget that
  "Personen" still shows inside its edit dialog. Contacts stay local.
- The "Anrufbeantworter" section of "Drei Spalten" now uses the same rows and filter bar as the call
  list (without the call type switch and grouping): amber voicemail icon, unseen dot for new
  messages, name, number with number type or "nicht im Telefonbuch", time and duration. The
  "Abspielen / Anrufen / Gelesen / Löschen" button row and the player bar are gone; selecting a row
  shows the player, the note and "Auf der Fritz!Box löschen" in the detail pane (double-click starts
  playback, "Anrufen" is in the person header). Playing still marks the message as read on the box
  and never deletes it; deleting still asks first.
- "Nach Person gruppieren" in "Drei Spalten" now shows one row per Person instead of the old pair
  of contacts and calls tables: avatar with initials, name (bold if the Person has unseen calls),
  "n Einträge · zuletzt <time>", small per-call-type counts with coloured icons and an unseen
  badge. A Person is a phonebook contact with all its numbers, otherwise a single caller; all
  anonymous callers form one Person (the old per-number grouping, e.g. "Unbekannt", is gone).
  The filter bar applies to the grouped rows too, and selecting a row opens the Person in the
  detail pane and marks them seen.
- The right pane of "Drei Spalten" now has the compact mockup structure: the shared person header
  (avatar, name, numbers with type, notes, "Anrufen" buttons, "Bearbeiten" or "Als Kontakt
  speichern"), an "Ausgewählter Anruf" panel (call type icon, bold call type, time, "Dauer" in
  monospace, device, line and number) or, for a voicemail, a panel with "Nachricht vom <time>", the
  player, the note that playing marks it as read on the Fritz!Box while it stays stored until you
  delete it, and a red "Auf der Fritz!Box löschen" button (still asks for confirmation). Below,
  "Verlauf mit <Name> (n)" lists one line per entry (unseen ones in bold) with an "anhören" button
  on voicemails that selects and plays that message. Switching the section clears the pane, so it
  never shows a stale person.
- The call list in "Drei Spalten" is now made of compact one-line rows (coloured call type icon,
  unseen dot, name in bold if unseen, number in monospace with number type or "<type> · nicht im
  Telefonbuch", time and duration) with a soft accent background for unseen and selected rows;
  live calls appear as rows too. A single filter bar replaces the five-column table header
  controls: search, empty-able from/to dates, an "Alle | Eingehend | Ausgehend | Verpasst" switch,
  the checkboxes "Nach Person gruppieren" and "Nur ungesehene", and "Alle als gesehen markieren"
  (shown only while there are unseen calls). An empty result shows "Keine Einträge für diese Suche
  oder diesen Zeitraum."; the filter survives a switch to "Personen" and back.
- Dialogs, the incoming-call popup and the running-call card now follow the theme in light and
  dark mode: the popup is a ringing card (round light-green phone icon, "Eingehender Anruf",
  name, number in monospace, primary "Kontakt anzeigen" and ghost "Schließen"; still display-only),
  the floating running-call card in "Personen" shows a live dot, "Gespräch läuft" above the name,
  a large timer and an "Öffnen" button, and settings, credentials, contact editing, phonebook
  picker, update dialogs, about and confirmation message boxes use theme buttons, inputs, check
  boxes, group boxes and progress bars with no hardcoded colours.
- "Sicherung & Import" in "Drei Spalten" now spans the list and the detail column (the detail pane
  is hidden while the section is shown) and shows its actions as cards in a responsive grid: one
  card "Sicherung" (back up, restore, last backup) and one card "Telefonbuch" (import from Box,
  import and export file), each with an icon title, a short description and normal-width buttons
  (primary for the main action). The "Personen" dialog uses the same panel. All actions work as
  before.
- "Drei Spalten" now looks like one piece: the navigation (with an icon per entry, round count
  badges for new missed calls and new voicemails instead of "(2 neu verpasst)", the active entry
  in the soft accent colour and "n Einträge lokal gespeichert" at the bottom), the list and the
  detail pane share the window edges and are separated only by thin divider lines. The running
  call appears as a light-green strip under the header bar with a live dot, "Gespräch läuft",
  name, timer and a "Verlauf öffnen" button.
- A person's history in "Personen" now looks like the design mockup: a shared person header
  (large avatar with initials, numbers prefixed with their type such as "Mobil", a "Telefonbuch"
  tag, accent "Anrufen" buttons, "Bearbeiten" and a trash icon), a strip "Gesamter Verlauf · n
  Einträge" (becoming "Gefiltert: … · Filter zurücksetzen"), day separators like "Sa., 7. Nov.",
  incoming and outgoing calls as chat bubbles, missed and rejected calls as coloured pills, and
  voicemails with a round play button, progress track and "Löschen". Unseen entries get an accent
  ring. Behaviour is unchanged.

### Fixed

- Restoring a backup is now refused while any background task is running, not only a sync or
  backup. Before, a voicemail action, marking messages as read or a Box phonebook import that was
  still running could write into the freshly restored data.
- After restoring a backup, "Drei Spalten" uses the backup's "gesehen" time right away instead of
  only after a restart or layout switch.
- Opening a second person while the first one's new voicemails are still being marked as read on
  the Fritz!Box now marks the second person's messages too; before, they were silently skipped.
- Playing a voicemail in "Personen" now clears its "neu" count in the sidebar right away.
- In "Drei Spalten", switching to another section and back left the previously selected list row
  highlighted while the detail pane was empty; clicking it again did nothing, so a lone voicemail
  could not be played again until restart. Switching sections now clears the list selection too.
- "Drei Spalten" now starts with list and detail pane at the mockup's 1.25 : 1 ratio, so the
  detail pane's "Verlauf mit …" list is no longer cut off on the right.
- "System" appearance now follows the desktop's dark/light preference even when Qt cannot see
  it (e.g. with the qt6ct platform theme on Hyprland/Sway): the app then reads and watches the
  XDG desktop portal's `color-scheme` setting.
- Filter bar of "Anrufliste" and "Anrufbeantworter": search, date fields, separator, call type
  switch and checkboxes are now vertically centred on one line instead of stepping upwards, the
  bar's inner padding is applied, and the date fields are as tall as the search field.
- Date filter fields show a calendar icon on their picker button. Typing, arrow keys or the
  mouse wheel in an empty date field now start from today instead of 01.01.2000, and typing
  "15.03.2025" with dots works.

- The incoming-call popup's "Kontakt anzeigen" now opens the right person; it used the caller
  table id instead of the phonebook contact (or the number for callers without a contact).
- Pausing and resuming a voicemail no longer fetches the audio from the Fritz!Box again; the
  second click on the play button toggles playback.
- In the narrow detail pane of "Drei Spalten", the number field of the contact form now
  gets the full row width; type and default choice sit on a second line.

### Added

- New setting "Darstellung" (System, Hell, Dunkel) in Einstellungen, plus a quick light/dark
  toggle ("Dunkles Design" / "Helles Design") in the window's menu button. The change applies
  immediately without a restart and is remembered; on "System" the app follows the desktop when it
  switches between light and dark.
- The window no longer has a menu bar or status bar. "Drei Spalten" shows a header bar and
  "Personen" a bottom strip with the connection state to the Fritz!Box (green dot when connected),
  "Stand HH:MM" of the last sync, an "Aktualisieren" button (also F5) and a menu button with
  "Einstellungen…", "Zugangsdaten ändern…", "Nach Updates suchen…" and "Über…". Sync results,
  sync errors and dial feedback appear there as short messages. The Telefonbuch import and export
  are reached only through "Sicherung & Import".
- New "Sicherung & Import" area (a section in "Drei Spalten", a dialog opened from the bottom of
  "Personen"). "Jetzt sichern …" saves a complete copy of your local data (calls, voicemails,
  Telefonbuch) to a file you choose, named `anrufverlauf-<date>.sqlite` by default, while the
  window stays usable; it shows when the last backup was made and how much it contained.
  "Wiederherstellen …" checks the file first and refuses files that are not a backup of this app
  or come from a newer version, then, after a confirmation, replaces your local data with the
  backup (backups from older versions are upgraded) and refreshes all lists. The Telefonbuch
  import and export and "Von Box importieren …" are available there too.
- Telefonbuch contacts can be managed right where a person is shown, in both layouts: "Bearbeiten"
  and "Löschen" in the header of a person who is in the Telefonbuch, and "Als Kontakt speichern"
  for a caller who is not (the form opens with that number filled in). "Personen" also has a
  "+ Kontakt" button in the sidebar. Adding a number to a contact merges that number's history
  into the person, and deleting a contact (after a confirmation) keeps all entries, which are then
  shown by number. Names update immediately in all lists. The form says that changes stay in the
  app and don't change the Fritz!Box's Telefonbuch.
- While a call is ringing or connected, both layouts show it prominently: a green bar across the
  window in "Drei Spalten", a floating card at the bottom right in "Personen". It shows the
  caller's name, the number, "Klingelt" or "Verbunden" and a duration that ticks every second,
  whatever you have open. Clicking it opens that person. It disappears when the call ends.
- New setting "Anordnung" under "Einstellungen…": "Drei Spalten" (the familiar tabs, still the
  default) or "Personen". "Personen" shows a sidebar of people sorted by their latest activity,
  each with their name, the type and time of the last call or voicemail; a person's several
  numbers appear as one entry. The layout switches immediately without a restart, running syncs
  and downloads keep going, and the choice is remembered.
- "Personen": selecting a person shows their history as a chat-style thread, newest at the bottom:
  incoming calls on the left, outgoing calls on the right (with duration, time and device),
  missed and rejected calls as centered notes, and voicemails as bubbles with play/pause, seek and
  position. Days are separated ("Heute", "Gestern", date). The header shows the name, all numbers
  with their type (Default number first), notes and an "Anrufen" button per number (none for
  anonymous callers). Playing a voicemail never deletes it; "Löschen" asks for confirmation first.
- "Personen": the sidebar now has filters that narrow the whole list of people: a search by name
  or number (typing "0171…" also finds "+49 171…"), a type filter (Alle / Neu / Verpasst / AB;
  "Verpasst" does not include rejected calls, "Neu" does not filter yet), quick date choices
  (Alles / Heute / Gestern / 7 Tage / 30 Tage) plus from/to dates, and a "Personen" / "Chronik"
  switch that lists all entries chronologically (click one to open the person). People without
  entries in the chosen period disappear. A "Filter aktiv" hint with "Alle Filter zurücksetzen"
  shows when a filter is on, and the open history is limited to the same dates. Search and dates
  are kept when you switch the layout; "/" and Ctrl+F focus the search.
- Unseen entries: missed calls (not rejected ones) and new voicemails are highlighted and counted.
  Opening a person marks everything of theirs as seen (and marks their new voicemails as read on
  the Fritz!Box), so the highlight is gone the next time you look. "Personen" shows bold people
  with a "(n neu)" badge, a count on the "Neu" filter (which now really shows only unseen entries)
  and outlined entries in the thread; "Drei Spalten" highlights the rows and counts them in the
  navigation. "Alle als gesehen markieren" clears everything at once. Older versions of the app
  keep working with the same database.
- "Drei Spalten" now has a navigation column on the left ("Anrufliste", "Anrufbeantworter",
  "Kontakte", "Sicherung & Import" – the last one is still empty) instead of tabs, switchable with
  Ctrl+1…4, and a detail pane on the right. Selecting a call, voicemail or contact shows the
  person's name, numbers, notes and an "Anrufen" button per number, the details of the selected
  call (type, time, duration, device, port) and the person's full history across all of their
  numbers. The "Gruppieren" switch in the call list is now called "Nach Person gruppieren".
- "Hilfe → Nach Updates suchen…" checks GitHub for a newer Release (only when triggered) and shows
  the release notes. "Jetzt aktualisieren" downloads the matching file with a cancellable progress
  dialog, verifies it against the Release's `SHA256SUMS`, swaps it in place of the running file and
  offers "Jetzt neu starten" / "Später"; a later check reports "Neustart ausstehend" instead of
  downloading again. Quitting the app during the download cancels it. The previous file is kept as
  `.old` and removed on the next start, together with any leftover `.new` from an aborted download
  (on Windows with retries while the old process still holds `.old`). When the app
  cannot update itself (running from source, folder not writable, unsupported OS, no matching file)
  the reason is shown and the release page opens instead. Only Releases after the first one
  shipping this feature can be installed via the menu.
- New "Hilfe" menu with "Über…" showing the app name, installed version, repository link and
  Python/Qt versions.

### Changed

- New look, taken from the UI mockup: one colour scheme for the whole app (light or dark,
  following the system), the IBM Plex fonts (bundled), and rounded, thin-bordered buttons,
  inputs and switches. The "Personen" sidebar is redesigned: an accent "+ Kontakt" button,
  search with an icon, "Personen | Chronik" and "Alle | Neu | Verpasst | AB" switches with a
  count badge, date chips, and date fields that can stay empty ("tt.mm.jjjj"). Each person
  shows an avatar with initials, the last activity with a coloured icon and its duration, the
  time and a badge for unseen entries. "Filter aktiv" and "Alle als gesehen markieren" only
  appear when they apply. New missed calls are marked in the theme's red, unseen entries in
  the history get an accent ring instead of an orange frame, and the running call uses the
  theme's colours.
- Release pipeline: the build fails if the built version differs from the tag, and every Release
  publishes a `SHA256SUMS` file (also mirrored to Forgejo).
- The app version is now derived from the git tag (setuptools-scm) instead of `pyproject.toml`;
  the build backend switched from `uv_build` to setuptools. Builds without git metadata get `0.0.0`.
- Internal: Background tasks accept any app error with a German message (not only Box errors) and
  can report progress and be cancelled, as groundwork for the app update. No visible change.

### Fixed

- A live call that ended without ever being answered now shows as "Verpasst" (highlighted
  like a new missed call) instead of "Eingehend" until the next sync.
- Credentials entered after cancelling the startup dialog now enable sync, dialing, Box
  import and Anrufbeantworter actions without a restart.
- Searching by number now also finds calls that are ringing or in progress (same
  matching rules as stored calls).
- Deleting a Telefonbuch contact no longer leaves its name on the call history:
  the name is cleared (or falls back to the Box Telefonbuch name) right away.
- Anrufbeantworter and Telefonbuch actions can no longer start while the app is
  quitting.
- No message boxes appear while the app is quitting.
- The settings and Box-import dialogs are freed when closed; a phonebook list that
  arrives after closing is dropped instead of reaching the hidden dialog.

### Changed

- Sorting now follows what a column shows: Telefonbuch → Nummern sorts by the first
  displayed number (normalized), Alle Anrufe → Name/Nummer and Kontakte → Name sort by
  the displayed label, case-insensitive (anonymous rows sort under "Anonym /
  unterdrückt" instead of jumping to the top), and the contact detail → Nummer column
  sorts by the normalized number.
- Duplicate numbers in imported Telefonbuch contacts (e.g. a vCard listing the same TEL
  twice) are no longer stored twice, and Telefonbuch imports (file and Box) are now
  all-or-nothing: if one fails halfway, nothing from it is stored.
- A file import now skips a contact as a duplicate whenever any Telefonbuch contact has
  exactly the same numbers. Before, it was imported anyway if two or more contacts had
  that number set.
- The Anrufbeantworter shows names from the local Telefonbuch, the same as the
  call list.
- Caller names are now resolved in one place (the Caller directory): the
  incoming-call popup and the name refresh after syncs and Telefonbuch changes
  use the same rules.
- Cancel is available while credentials are being checked.
- `SyncService.sync_calls()`/`sync_voicemail()` now commit once per full sync
  instead of once per synced call/voicemail message. Sync is idempotent and
  safely re-runnable, so a batch left uncommitted by a hard kill mid-sync is
  simply re-fetched on the next run.

## [1.0.1] - 2026-07-14

### Changed

- Contact display-name resolution (runs after every sync and every local
  "Telefonbuch" edit) now loads the local and box phonebooks into memory once
  and writes all changed names in a single transaction, instead of running two
  lookup queries and a separate commit per contact.
- The "Telefonbuch" tab's contact list now loads all matching contacts and
  their phone numbers in a single query, instead of one extra query pair per
  contact on every reload/search keystroke.
- Forgejo release now attaches the same Linux and Windows executables as
  the GitHub release, instead of being changelog-notes-only. Since this
  Forgejo runner is aarch64 and can't build the x86_64/Windows binaries
  itself, it polls GitHub's public release API (up to 20 minutes) until
  the GitHub Actions build publishes them, then downloads and re-uploads
  them as Forgejo release assets — works regardless of which remote's tag
  push happens to land first.

## [1.0.0] - 2026-07-13

### Added

- App icon: a red history-ring with a yellow phone glyph inside, in the
  spirit of the Fritz!Box branding colors. Used for the window/taskbar icon,
  the system tray icon, and (embedded via PyInstaller) the Windows `.exe`.
- Keyboard shortcuts: `/` or `Ctrl+F` focuses the current tab's search box,
  `Ctrl+D` dials the currently selected row (in "Alle Anrufe",
  "Anrufbeantworter", and "Telefonbuch"), and `Ctrl+1`/`Ctrl+2`/`Ctrl+3`
  switch between tabs.

### Changed

- Settings dialog (Einstellungen) changes now apply immediately instead of
  requiring an app restart: the auto-sync interval, phonebook selection, and
  incoming-call popup toggle all take effect on save.

### Fixed

- Quitting the app while the Einstellungen or "Von Box importieren…" dialog's
  phonebook list is still being fetched from the box no longer risks
  destroying the still-running background thread (the same
  SIGABRT-on-destroying-a-running-QThread crash class already guarded
  against for sync/import/dial/voicemail workers) - `closeEvent()` now waits
  for these fetches too before actually closing.

## [0.12.0] - 2026-07-12

### Added

- Settings dialog: the "Telefonbücher" picker now explains what it's used
  for, and offers a manual comma-separated phonebook-ID entry field as a
  fallback when the box is unreachable or no credentials are stored (the
  name-based checkbox list needs a live connection to populate). "Alle
  Telefonbücher einbeziehen" also stays selectable in that case, since it
  doesn't require knowing the box's phonebook names.
- New setting: closing the main window can now minimize it to the system tray instead of quitting,
  so the call monitor keeps running in the background. When enabled, right-clicking the tray icon
  offers "Anzeigen" (restore) and "Beenden" (quit); clicking the icon also restores the window.

### Changed

- "Von Box importieren…" now asks which of the box's phonebooks to import
  from each time it's run, via a small live-fetched picker dialog, instead
  of reusing the Einstellungen phonebook selection. That setting now only
  controls background name resolution.

## [0.11.0] - 2026-07-12

### Added

- Fritz!Box credentials: if a sync fails due to wrong credentials
  (username/password), the credentials dialog is shown again and the sync
  is automatically retried after saving — no more app restart needed. A
  new "Zugangsdaten ändern…" menu item also allows changing credentials
  manually at any time.
- Credentials dialog: "Passwort anzeigen" checkbox to verify the typed
  password in plain text.

### Fixed

- Credentials dialog: OK used to close the dialog immediately without
  actually verifying the entered credentials against the box — a wrong
  address/username/password went unnoticed until the next sync failed.
  OK now verifies the connection via a real, authenticated call (in the
  background; the dialog stays open and locked meanwhile); on failure the
  dialog stays open with an error message instead of closing.

## [0.10.0] - 2026-07-12

### Added

- Phonebook import: CSV files from common address-book export formats
  (one contact per line, semicolon-separated, columns like "Last Name",
  "First Name", "Company", "Home"/"Mobile"/"Business"/"Fax" etc.) are now
  recognized and imported in addition to the app's own export format.

### Fixed

- Phonebook import (CSV/vCard): files with cp1252/ISO-8859-1 encoding
  (e.g. exports from jAnrufmonitor or older Windows address books) caused
  a crash (`UnicodeDecodeError`) instead of an error message; these are
  now read correctly via an automatic fallback.

## [0.9.0] - 2026-07-11

### Added

- Forgejo and GitHub Actions release workflows: pushing a version tag now
  builds a Windows `.exe` and a Linux executable via PyInstaller and
  publishes them as a release on each remote, using
  `scripts/changelog_section.sh` to pull that version's changelog section
  as the release notes.

## [0.8.0] - 2026-07-11

### Added

- Search box (by name or number) in Alle Anrufe's ungrouped mode, matching
  the search already available in grouped mode. Combines with the active
  date/"neu verpasst" filter and also narrows live (ringing/connected) calls,
  without affecting the global unread-missed-calls badge.
- Tooltips on the "Datum" and "Dauer" column headers in the call tables (Alle
  Anrufe and the contact detail history), explaining that the Fritz!Box only
  reports call timestamps and durations with minute precision (no seconds).

### Changed

- Moved the Telefonbuch tab's "Importieren …", "Exportieren …" and "Von Box
  importieren …" buttons into a new "Telefonbuch" menu in the menu bar,
  decluttering the tab's button row (now just Neu/Bearbeiten/Löschen).
- Moved "Jetzt synchronisieren" from a standalone button into the "Datei"
  menu (shortcut: F5).
- "Gruppieren" toggle in Alle Anrufe: now lines up with the content below it,
  no longer looks stuck in a pressed state, and its label switches to
  "Gruppierung aufheben" while active.
- Grouped view: the left contact table is narrower (1/3 instead of 2/3 of
  the available width) and no longer shows a redundant "Nummer" column,
  since the number is already shown in the right-hand call history once a
  contact is selected.
- The search boxes in Alle Anrufe's grouped and ungrouped modes now share
  their text: typing in one mirrors into the other, so switching the
  "Gruppieren" toggle no longer resets or duplicates what you were searching
  for.
- Every place a phone number is shown as text (contact call history, Alle
  Anrufe, Anrufbeantworter, Telefonbuch, the "Anrufen: …" context menu, the
  incoming-call tray/popup, and dial status-bar messages) now uses the same
  human-readable `+49 176 12345678`-style spacing instead of a mix of raw
  and unformatted numbers. Dialing, the phonebook, and search still use the
  unformatted number underneath - only the displayed text changed.

### Fixed

- Grouped mode's contact call history ("Nummer" column) showed the Fritz!Box's
  raw national-format number (e.g. `0176123456`) instead of the `+49…`
  formatting used everywhere else.
- Searching Alle Anrufe or the grouped contact list by a number's national
  form (e.g. `0176…`) found nothing, since numbers are stored in E.164
  (`+49176…`); the search now also matches national (leading `0`) and
  `00`-international queries against the stored number.

## [0.7.0] - 2026-07-11

### Changed

- Merged the "Kontakte" tab into "Alle Anrufe": a "Gruppieren" toggle now switches
  the same tab between the flat, chronological call list and the previous
  Kontakte view (search, per-contact detail panel with call history). Kontakte
  never held any data of its own — every row came from the calls table, grouped
  by number — so the merge drops no functionality and takes the app from four
  tabs to three (Alle Anrufe, Anrufbeantworter, Telefonbuch).

## [0.6.0] - 2026-07-10

### Added

- Settings dialog (Datei → Einstellungen…) for the sync interval, which phonebooks to
  include, and the incoming-call popup toggle — previously only editable by hand-editing
  the TOML config file. Changes are saved immediately but require an app restart to take
  effect, since the sync interval and phonebook selection are still wired up only once at
  startup.

## [0.5.1] - 2026-07-09

### Changed

- Replaced ASCII Umlaut workarounds (`ae`/`oe`/`ue`) with real Umlaute (`ä`/`ö`/`ü`) throughout
  comments, docstrings, and string literals in `src/` and `tests/`.

## [0.5.0] - 2026-07-09

### Added

- Real deletion of Anrufbeantworter messages: the "Löschen" button calls the Fritz!Box's
  `DeleteMessage` action directly, replacing the old local-only "Ausblenden".

### Changed

- Anrufbeantworter tab redesign: a visible action row (Abspielen/Anrufen/Gelesen/Löschen,
  each enabled only when applicable to the current selection) replaces the right-click
  context menu, and the player moved to the bottom of the tab. The seek bar now jumps to
  the clicked position instead of only reacting to dragging the handle. "Ausblenden" is
  gone — deleting a message removes it for real, and playing/marking a message read now
  clears its unread styling immediately instead of waiting for the next sync. Sync now
  also prunes messages that were deleted on the box through another channel (e.g. a
  handset), so the local list stays in sync with the box's actual state.

### Fixed

- `voicemail_audio()` (the voicemail playback download) had no request timeout, unlike
  every other Fritz!Box network call — a stalled download could leave the Anrufbeantworter
  tab stuck on "Lade Nachricht …" indefinitely instead of surfacing a connection error.

## [0.4.0] - 2026-07-09

### Added

- New "Anrufbeantworter" tab: lists the Fritz!Box's answering-machine messages (via the
  `X_AVM-DE_TAM` TR-064 service), with in-app playback (right-click "Abspielen" or
  double-click a row), "Anrufen" to call back, and "Ausblenden" to hide a message locally
  (the message itself stays on the box; this is a local-only "delete" by design). New/unheard
  messages are shown bold and red, mirroring the box's own read state; playing a message marks
  it read on the box too, which shows up after the next sync.

## [0.3.0] - 2026-07-08

### Added

- Click-to-dial: right-click a phone number in the Kontakte, Alle Anrufe, or contact-detail
  views and choose "Anrufen" to dial it via the Fritz!Box's Wählhilfe (rings a connected
  handset).
- Click-to-dial now also works on the Telefonbuch tab: right-click a contact with one stored
  number to dial it directly, or with several numbers to pick one from a submenu. Contacts with
  2+ numbers can optionally get a user-set "Standardnummer" (a radio button per number row in
  the edit dialog), which then dials directly from a top-level context-menu entry instead of
  requiring the submenu.

## [0.2.0] - 2026-07-08

### Changed

- "Alle Anrufe" is now the first tab (before "Kontakte"), since it's the app's main feature.

### Added

- Sync with the Fritz!Box now runs automatically on startup, not just on manual trigger.
- Bigger, always-on-top incoming-call popup alongside the tray notification, showing the
  caller's contact notes and a "Kontakt anzeigen" action; toggleable via the new
  `show_incoming_call_popup` config option (default on).

### Fixed

- Quitting the app while a sync (or other background `QThread`) was still running could
  hang or crash with `SIGABRT`; threads are now properly stopped before the app exits.

## [0.1.0] - 2026-07-03

### Added

- Initial release: searchable call list synced from a Fritz!Box (TR-064) into a local
  SQLite database, with per-contact interaction history.
- Live incoming-call notifications via the Fritz!Box call monitor (port 1012).
- "Alle Anrufe" view with date filtering and click-to-contact navigation.
- Missed-call tracking and call-type icons.
- Local phone book with import/export and Fritz!Box sync.
- Double-click-to-phonebook from the Kontakte and Alle Anrufe tabs.
- UI cleanup: consistent table heights, date formatting, sorting, and click behavior.

### Fixed

- Cross-thread SQLite connection bug in the live call-notification worker.
- Devices reporting as `-1` now display correctly.
