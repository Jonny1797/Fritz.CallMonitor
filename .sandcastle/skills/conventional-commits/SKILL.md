---
name: conventional-commits
description: Enforces the Conventional Commits format (type(scope): summary) for every git commit message Claude writes, across all projects. Use this whenever about to run `git commit`, use the code-committer agent, or otherwise craft a commit message — even if the user just says "commit this" without mentioning conventional commits by name. Covers picking the right type (feat/fix/docs/refactor/perf/test/build/ci/chore/revert), scoping, breaking-change notation, and body/footer formatting.
---

# Conventional Commits

Every commit message Claude writes should follow the [Conventional Commits](https://www.conventionalcommits.org/) format, by default, across all repositories. This gives every project a consistent, machine-parseable history — changelogs, semantic-version bumps, and `git log --grep` filtering all depend on the type prefix being reliable.

If a project's `CLAUDE.md` or the user explicitly specifies a different commit convention, follow that instead — it overrides this default for that repository. Otherwise, apply this format even in repos whose existing history doesn't follow it; don't let past style dictate future commits unless asked to match it.

## Format

```
<type>(<scope>): <summary>

<body>

<footer>
```

- **type** (required) — one of:
  - `feat` — a new feature or capability for the user
  - `fix` — a bug fix
  - `docs` — documentation only
  - `style` — formatting, whitespace, missing semicolons; no code behavior change
  - `refactor` — code change that neither fixes a bug nor adds a feature
  - `perf` — a change that improves performance
  - `test` — adding or correcting tests
  - `build` — build system or external dependencies (npm, pip, tox, Dockerfile)
  - `ci` — CI configuration/scripts
  - `chore` — routine maintenance that doesn't fit the above (repo cleanup, config tweaks)
  - `revert` — reverts a previous commit
- **scope** (optional) — the module, package, or area affected, in parentheses, lowercase, no spaces: `feat(auth):`, `fix(mediasorter):`. Omit it when the change is repo-wide or a scope would be noise.
- **summary** (required) — imperative mood ("add", not "added"/"adds"), lowercase after the colon, no trailing period, ideally under ~72 characters.
- **body** (optional) — one blank line after the summary, then free text explaining *why*, wrapped like normal prose. Skip it for genuinely trivial changes.
- **footer** (optional) — blank line, then metadata: `Fixes #123`, `Refs #456`, or breaking-change notices.

## Breaking changes

Mark them either with a `!` before the colon or a footer (or both):

```
feat(api)!: remove deprecated v1 endpoints

BREAKING CHANGE: v1 routes are gone; clients must migrate to /v2.
```

## Examples

**Input:** deleted three unused legacy scripts from the repo root
**Output:** `chore: remove unused legacy scripts`

**Input:** fixed a crash when exiftool isn't installed
**Output:** `fix(sortv2): handle missing exiftool binary gracefully`

**Input:** added dark mode toggle to settings page
**Output:** `feat(settings): add dark mode toggle`

**Input:** reworked the metadata cache to batch exiftool calls per year instead of per file
**Output:**
```
perf(sortv2): batch exiftool calls per year folder

Per-file exiftool invocations dominated runtime on large photo
libraries. Batching to one call per year folder cuts wall-clock
time substantially on typical collections.
```

## Multiple unrelated changes

If staged changes span unrelated concerns (e.g. a bug fix and a docs update), prefer separate commits over one message trying to cover both — Conventional Commits works best with one type per commit. If the user wants them combined anyway, pick the type that reflects the primary change and mention the rest in the body.
