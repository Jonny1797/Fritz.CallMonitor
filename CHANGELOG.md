# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/2.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.1.0] - 2026-12-06

### Added

- CI pipeline on Forgejo (`.forgejo/workflows/ci.yml`): every branch push runs the type check
  (mypy), lint (ruff check), style check (ruff format --check) and the test suite.
- New setting "Anordnung" in Einstellungen: "Drei Spalten" (default) or "Personen". The layout
  switches immediately without a restart and is remembered; running syncs and downloads keep going,
  search and dates are carried over, and a ringing or connected call stays visible with its running
  duration.
- "Personen" layout: a sidebar of people sorted by their latest activity (avatar with initials,
  name, last activity with a coloured icon, duration and time, badge for unseen entries; a person's
  several numbers appear as one entry), with an accent "+ Kontakt" button and filters that narrow
  the whole list: search by name or number (typing "0171…" also finds "+49 171…"), "Alle | Neu |
  Verpasst | AB" ("Verpasst" excludes rejected calls) with a count badge, date chips (Alles / Heute
  / Gestern / 7 Tage / 30 Tage) plus from/to dates that can stay empty, and a "Personen | Chronik"
  switch that lists all entries chronologically. "Filter aktiv" with "Alle Filter zurücksetzen"
  appears when a filter is on; "/" and Ctrl+F focus the search.
- "Personen": selecting a person shows their history as a chat-style thread, newest at the bottom,
  below a person header (large avatar, numbers with their type such as "Mobil", default number
  first, notes, "Telefonbuch" tag, an "Anrufen" button per number, none for anonymous callers). A
  strip shows "Gesamter Verlauf · n Einträge" or "Gefiltert: … · Filter zurücksetzen" (the thread
  follows the sidebar's dates); days are separated ("Heute", "Gestern", "Sa., 7. Nov."), incoming
  and outgoing calls are bubbles, missed and rejected calls coloured pills, voicemails have a round
  play/pause button, seek track and "Löschen". The status strip at the bottom offers "Sicherung &
  Import" as a dialog.
- Unseen entries: missed calls (not rejected ones) and new voicemails are highlighted and counted
  in both layouts. Opening a person marks everything of theirs as seen and marks their new
  voicemails as read on the Fritz!Box; playing a voicemail clears its count right away. "Alle als
  gesehen markieren" clears everything at once. Older versions of the app keep working with the
  same database.
- Telefonbuch contacts can be managed where a person is shown, in both layouts: "Bearbeiten" and
  "Löschen" for a person in the Telefonbuch, "Als Kontakt speichern" for a caller who is not (the
  form opens with that number filled in). Adding a number to a contact merges that number's
  history into the person; deleting a contact (after a confirmation) keeps all entries, which are
  then shown by number. Names update immediately everywhere. Changes stay in the app and don't
  touch the Fritz!Box's Telefonbuch.
- While a call is ringing or connected, both layouts show it: a light-green strip under the header
  bar in "Drei Spalten" ("Verlauf öffnen"), a floating card above the bottom bar in "Personen"
  ("Öffnen"). It shows a live dot, "Eingehender Anruf" while ringing or "Gespräch läuft" once
  answered, the caller's name and number and a duration that ticks every second; clicking it opens
  that person. It disappears when the call ends.
- Backup and restore ("Sicherung & Import"): "Jetzt sichern …" saves a complete copy of the local
  data (calls, voicemails, Telefonbuch) to a file you choose (default `anrufverlauf-<date>.sqlite`)
  while the window stays usable, and shows when the last backup was made and how much it contained.
  "Wiederherstellen …" refuses files that are not a backup of this app or come from a newer
  version, and refuses to run while a background task is running; after a confirmation it replaces
  the local data (older backups are upgraded) and refreshes all lists, including the "gesehen"
  state. The Telefonbuch import and export and "Von Box importieren …" live there too.
- New setting "Darstellung" (System, Hell, Dunkel) in Einstellungen, plus a quick "Dunkles Design"
  / "Helles Design" toggle in the window's menu button. It applies immediately and is remembered;
  on "System" the app follows the desktop's light/dark switch, also when Qt cannot see it (e.g. the
  qt6ct platform theme on Hyprland/Sway) by watching the XDG desktop portal's `color-scheme`.
- "Nach Updates suchen…" in the window's menu checks GitHub for a newer Release (only when
  triggered) and shows the release notes. "Jetzt aktualisieren" downloads the matching file with a
  cancellable progress dialog, verifies it against the Release's `SHA256SUMS`, swaps it in place of
  the running file and offers "Jetzt neu starten" / "Später"; a later check reports "Neustart
  ausstehend" instead of downloading again. Quitting during the download cancels it. The previous
  file is kept as `.old` and removed on the next start, together with any leftover `.new` (on
  Windows with retries while the old process still holds `.old`). When the app cannot update itself
  (running from source, folder not writable, unsupported OS, no matching file) the reason is shown
  and the release page opens instead. Only Releases after the first one shipping this feature can
  be installed this way.
- "Über…" in the window's menu shows the app name, installed version, repository link and
  Python/Qt versions.

### Changed

- New look, taken from the UI mockup: one colour scheme for the whole app in light and dark, the
  IBM Plex fonts (bundled), and rounded, thin-bordered buttons, inputs, check boxes and switches.
  Settings, credentials, contact editing, phonebook picker, update, about and confirmation dialogs
  use the theme with no hardcoded colours. The incoming-call popup is a ringing card (round phone
  icon, "Eingehender Anruf", name, number, "Kontakt anzeigen" and "Schließen").
- The window no longer has a menu bar or status bar. "Drei Spalten" shows a header bar and
  "Personen" a bottom strip with the connection state to the Fritz!Box (green dot when connected),
  "Stand HH:MM" of the last sync, an "Aktualisieren" button (also F5) and a menu button with
  "Einstellungen…", "Zugangsdaten ändern…", "Nach Updates suchen…" and "Über…". Sync results,
  errors and dial feedback appear there as short messages. The Telefonbuch import and export moved
  to "Sicherung & Import".
- "Drei Spalten" replaces the tabs with a navigation column ("Anrufliste", "Anrufbeantworter",
  "Kontakte", "Sicherung & Import", each with an icon; Ctrl+1…4), round count badges for new
  missed calls and new voicemails, and "n Einträge lokal gespeichert" at the bottom. Navigation,
  list and a detail pane on the right share the window edges, separated by thin divider lines;
  list and detail start at a 1.25 : 1 ratio.
- "Anrufliste" is made of compact one-line rows (coloured call type icon, unseen dot, name in bold
  if unseen, number with its number type or "nicht im Telefonbuch", time and duration); live calls
  appear as rows too. One filter bar replaces the table header controls: search, from/to dates
  that can stay empty (with a calendar button; typing "15.03.2025" works), "Alle | Eingehend |
  Ausgehend | Verpasst", "Nach Person gruppieren", "Nur ungesehene" and "Alle als gesehen
  markieren" (only while there are unseen calls). The filter survives a switch to "Personen" and
  back.
- "Nach Person gruppieren" (formerly "Gruppieren") shows one row per Person instead of the pair of
  contacts and calls tables: avatar, name, "n Einträge · zuletzt <time>", per-call-type counts and
  an unseen badge. A Person is a Telefonbuch contact with all its numbers, otherwise a single
  caller; all anonymous callers form one Person.
- The detail pane of "Drei Spalten" shows the person header, the selected call (type, time,
  duration, device, line, number) or voicemail (player, the note that playing marks it as read on
  the Fritz!Box while it stays stored, and "Auf der Fritz!Box löschen", still with confirmation),
  and "Verlauf mit <Name> (n)" across all of the person's numbers, with "anhören" on voicemails.
- "Anrufbeantworter" in "Drei Spalten" uses the same rows and filter bar as the call list. The
  "Abspielen / Anrufen / Gelesen / Löschen" button row and the player bar are gone: playback and
  deleting are in the detail pane (double-click starts playback), "Anrufen" in the person header.
  Playing never deletes a message. The Anrufbeantworter shows names from the local Telefonbuch,
  the same as the call list.
- "Kontakte" (formerly the "Telefonbuch" tab) lists the local Telefonbuch as rows sorted by name
  (avatar, name, first number plus "+n", "Telefonbuch" tag), with a search over name and number
  and a "Neuer Kontakt" button. Editing happens in the detail pane instead of a dialog (number rows
  with type and remove button, notes, save, cancel, delete with confirmation).
- "Sicherung & Import" shows its actions as cards ("Sicherung", "Telefonbuch") spanning the list
  and detail columns.
- Duplicate numbers in imported Telefonbuch contacts (e.g. a vCard listing the same TEL twice) are
  no longer stored twice, and Telefonbuch imports (file and Box) are all-or-nothing: if one fails
  halfway, nothing from it is stored.
- A file import now skips a contact as a duplicate whenever any Telefonbuch contact has exactly the
  same numbers. Before, it was imported anyway if two or more contacts had that number set.
- Caller names are resolved in one place (the Caller directory): the incoming-call popup and the
  name refresh after syncs and Telefonbuch changes use the same rules.
- Cancel is available while credentials are being checked.
- `SyncService.sync_calls()`/`sync_voicemail()` now commit once per full sync instead of once per
  synced call/voicemail message. Sync is idempotent, so a batch left uncommitted by a hard kill
  mid-sync is simply re-fetched on the next run.
- Release pipeline: the build fails if the built version differs from the tag, and every Release
  publishes a `SHA256SUMS` file (also mirrored to Forgejo).
- The app version is now derived from the git tag (setuptools-scm) instead of `pyproject.toml`;
  the build backend switched from `uv_build` to setuptools. Builds without git metadata get `0.0.0`.

### Fixed

- A live call that ended without ever being answered now shows as "Verpasst" (highlighted like a
  new missed call) instead of "Eingehend" until the next sync.
- Credentials entered after cancelling the startup dialog now enable sync, dialing, Box import and
  Anrufbeantworter actions without a restart.
- Searching by number now also finds calls that are ringing or in progress (same matching rules as
  stored calls).
- Deleting a Telefonbuch contact no longer leaves its name on the call history: the name is cleared
  (or falls back to the Box Telefonbuch name) right away.
- Anrufbeantworter and Telefonbuch actions can no longer start while the app is quitting.
- No message boxes appear while the app is quitting.
- The settings and Box-import dialogs are freed when closed; a phonebook list that arrives after
  closing is dropped instead of reaching the hidden dialog.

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
