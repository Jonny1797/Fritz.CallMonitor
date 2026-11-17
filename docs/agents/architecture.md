# Architecture & layering

Package: `src/fritz_callhistory/`.

| Module | Role |
|---|---|
| `fritz/client.py` | Thin wrapper around `fritzconnection` (TR-064); returns its own `FritzCallListEntry`, never fritzconnection's `Call`. See [fritzbox.md](fritzbox.md). |
| `gui/main_layout.py` / `gui/classic_layout.py` | `MainLayout`: the interface of the main window's central area (`reload`, `focus_search`, `dial_selected`, `show_person`, Live call hooks, `filter_state`, Telefonbuch import/export, signals `call_requested` / `unseen_counts_changed` / `live_call_ended` / `backup_requested` / `restore_requested`). `MainWindow` talks to its central area only through it; `ClassicLayout` (navigation column + stack + `gui/detail_pane.py`'s `DetailPane`, "Drei Spalten") and `gui/people_layout.py` (`PeopleLayout`, "Personen"; the right side is `gui/person_thread.py`'s `PersonThread`, whose header also edits/deletes/creates Telefonbuch contacts via `Telefonbuch` + `ContactEditDialog` and emits `contact_changed`) implement it; `Config.layout` (`"classic"` | `"people"`) picks one and `MainWindow._switch_layout` swaps it live. |
| `gui/live_calls.py` | Pure `LiveCall` / `LiveCallState` for Live calls in Alle Anrufe (state, label/icon, new-missed?); the model holds `CallWithContact \| LiveCall`. |
| `gui/running_call.py` | `RunningCallDisplay`: the running Live call (Klingelt / Verbunden, ticking duration) as green bar in `ClassicLayout` and floating card in `PeopleLayout`; fed by the layouts' Live call hooks, emits `person_requested`. |
| `fritz/call_types.py` | Pure `CallType` enum (Box codes only) + helpers (missed?, outgoing?, counterparty number, label, icon). No fritzconnection import. |
| `fritz/callmonitor.py` | Raw TCP call-monitor protocol (port 1012). See [fritzbox.md](fritzbox.md). |
| `sync/` | Bridges `fritz/` and `db/`. `normalize.py` (phone numbers), `service.py` (`SyncService.sync_calls()` / `sync_phonebook()`), `phonebook_io.py` (file formats only: parse/write XML, CSV, vCard), `telefonbuch.py` (`Telefonbuch`: the only write path to the local Telefonbuch; owns normalization, dedupe, Default number rule, file import and Box import policies; works on `ContactDraft`/`NumberDraft`), `caller_directory.py` (`CallerDirectory`: who is behind a number; `CallerIdentity.telefonbuch_contact_id` is the owning Telefonbuch contact), `history.py` (Qt-free `people(connection, filter)`, `entries(connection, person_key, filter)` with `HistoryFilter` (search, date range, kind) (calls + voicemails of a Person, ascending, never `ACTIVE_*`) `person_header()`, and the Unseen rules (`is_unseen_call`, `mark_person_seen`, `unseen_totals`; per-person "seen until" in table `person_seen`, global time in `sync_state`): grouped only via the Caller directory), `box_gateway.py` (`BoxGateway`: the app's one way to act on the Fritz!Box with the stored login). |
| `db/` | Raw `sqlite3` + repository pattern in `db/repository.py`. No ORM. See [database.md](database.md). |
| `gui/` | PySide6 widgets, table models (`gui/models.py`: each table is one `Column` tuple — header, display, sort key, tooltip — feeding `TableModel`, `ColumnSortProxy` and `configure_table`), Background tasks (`gui/background_tasks.py`), call monitor thread (`gui/callmonitor_worker.py`). |
| `app_update/` | App updater (no Qt imports): `AppUpdater.check()` compares the latest Release with the installed version (PEP 440) and decides self-update vs. release-page fallback; `install()` downloads `<name>.new`, verifies it against the Release's `SHA256SUMS`, then renames running file → `.old`, `.new` → original name (no rollback); `cleanup_previous()` (called at start on a daemon thread) deletes a leftover `.old` and an aborted `.new`, retrying for a few seconds because Windows keeps `.old` locked until the old process exits; a quit during download cancels the install; `restart_command()` gives the argv for the restart. The Release source seam (`ReleaseSource`: latest Release + `open_download`) has a GitHub adapter (`github.py`, stdlib `urllib`; env `FRITZ_UPDATE_REPO=<owner>/<repo>` points it at a test repo, see [../testing/app-update.md](../testing/app-update.md)) and test fakes. |
| `app.py` | Entry point; builds one `BoxGateway` and passes it to `MainWindow(connection, config, gateway, app_updater)`. See [threading.md](threading.md). |
| `credentials.py` / `config.py` / `paths.py` | Password in OS keyring; everything else in a TOML file under a `platformdirs` path. |

## Layering rules

- `gui/` **never calls `FritzBoxClient` (TR-064) directly** — network work goes through the Box gateway (`sync/box_gateway.py`), run as a Background task via `BackgroundTasks`. Views and `CredentialsDialog` receive the gateway and check `gateway.has_credentials` when needed; `SettingsDialog` and `PhonebookPickerDialog` stay gateway-free — `MainWindow` loads the phonebook list for them and hands it over.
- `gui/` may use: `db/` repositories, pure helpers from `sync/` (`normalize`, `phonebook_io`, `telefonbuch`, `caller_directory`, `box_gateway`), `fritz.exceptions`, `fritz.call_types` (the one place that knows call-type codes: missed, outgoing, counterparty number, labels, icons), and the call monitor via `gui/callmonitor_worker.py`.
- `gui/` reaches GitHub only through the App updater (`app_update/`), run as a Background task, and only when the user triggers Hilfe → Nach Updates suchen….
- Nothing above `fritz/` imports `fritzconnection` or catches its/`requests`' exceptions — `fritz/client.py` translates them into `fritz/exceptions.py` types.
- Caller identity always comes from the Caller directory (`sync/caller_directory.py`) — don't add a separate matching path. (The Telefonbuch tab's "edit the contact that owns this number" via `find_by_number` is Telefonbuch editing, not identity.)

## Conventions

- Search is debounced (`install_debounced_search` in `gui/models.py`) and filtered SQL-side with `LIKE` in the repositories, not in a Qt proxy.
- **Never put the Fritz!Box password in the config file** — keyring only (`credentials.py`).
