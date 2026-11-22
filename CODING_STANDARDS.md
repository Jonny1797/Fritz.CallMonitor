# Coding standards

Judgement calls for review. Mechanical rules live in the tooling (ruff, mypy, the
pre-commit hook, `tests/conftest.py`), not here.

## Tests

- **A test reproduces the lifecycle the app uses.** If the app hides a dialog after
  `exec()`, the test hides it too; destroying it (`deleteLater()`, `close()` on a
  `WA_DeleteOnClose` widget) proves a different path. Check the construction site
  before trusting a test of "late result after close".
- **Every code path an acceptance criterion names has a test.** A second
  construction site, a fallback, a first-start path: "not covered by a test" means
  the criterion is not proven.

## Qt objects

- **A dialog run with `exec()` does not outlive its use.** Create it as a local
  without a long-lived owner, or set `WA_DeleteOnClose`; a dialog parented to
  `MainWindow` and never deleted leaks one instance per opening and keeps receiving
  late Background task results.
- **Timeouts that guard each other are linked by a test.** When one wait (a
  failsafe, a dialog timeout) must outlast another (a network timeout), a test
  asserts the ordering from both constants, as
  `test_default_failsafe_outlasts_one_box_request` does.
