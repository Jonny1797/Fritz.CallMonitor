# Sandbox skills

Mounted read-only at `/home/agent/.claude/skills` in every Sandcastle sandbox
(see `main.mts`). The host's own `~/.claude` skills and plugins are not visible
in the sandbox; only what is here.

These are pinned copies, so a plugin update on the host never changes a run.
To update one, diff it against the new upstream version and copy it over.

| Skill             | Source                                                          |
| ----------------- | --------------------------------------------------------------- |
| `diagnosing-bugs` | `mattpocock-skills` 1.3.2, `skills/engineering/diagnosing-bugs` (MIT, see its `LICENSE`; `agents/openai.yaml` left out) |
| `conventional-commits` | Own skill, `~/.claude/skills/conventional-commits` (as of 2026-11-17) |

Keep the copies unedited, so diffs against upstream stay clean. Adapt them for
unattended runs in `prompt.md` instead.
