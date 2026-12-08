# Agent instructions

This repository is a skills corpus plus the tooling that keeps it small. Read this before changing anything under `skills/`, `evals/`, or `scripts/`.

## Commands

```bash
mise run lint                                      # validate every skill before any commit
mise run eval                                      # run trigger and case evals before any commit
mise exec -- python scripts/skills_cli.py route "<prompt>"
mise run audit                                     # overlap report
mise run check                                     # lint, attribution, evals, tests, Ruff
```

The toolchain is Python 3.11+ standard library only. Do not add runtime dependencies.

## Layout

| Path | Holds | Visible to the model |
| --- | --- | --- |
| `skills/routers/<name>/` | Routers. They only choose and load atomic skills. Six at most. | Always |
| `skills/atomic/<name>/` | Skills that do one job. | Hidden; reached through a router |
| `skills/niche/<name>/` | Tool-adjacent skills (`aws-*`, `cloudflare*`, `wrangler*`, ...). | Hidden; on demand only |
| `skills/_shared/addenda/<tier>/<harness>.md` | Harness notes applied to a whole tier. | Composed in |

A skill directory contains `SKILL.md` and optionally `references/`, `scripts/`, `addenda/`, `agents/openai.yaml`, `ATTRIBUTION.md`.

## Skill format

Frontmatter is a strict YAML subset. Quote any value containing `: ` or ` #`.

```markdown
---
name: review-diff                      # equals the directory name
description: Review a diff or pull request for bugs, regressions, and missing tests. Use for "review this", "check my PR", or before merging.
disable-model-invocation: true         # atomic and niche only
metadata:
  origin: original                     # original | adapted
  tags: review, diff                   # comma-separated string
  keywords: LGTM, changeset, sign off  # optional: what users say that the description does not
---
```

- Allowed top-level keys: `name`, `description`, `license`, `compatibility`, `allowed-tools`, `metadata`, `disable-model-invocation`, `argument-hint`. Everything else goes under `metadata`, and every `metadata` value is a string.
- `description` leads with the capability, then the trigger phrases. One line, at most 1024 characters, no angle brackets.
- `metadata.keywords` lists words and short phrases users type for this job that the description does not contain. They are indexed for `route` and counted by `audit`, and no model ever sees them, so they cannot fix a skill a model fails to pick. At most twelve; one that repeats the description draws a lint warning.
- **Routers** add `metadata.routes: a, b, c` and name each route in the body in backticks, with the condition for choosing it. They carry no hide flag.
- **Atomic and niche** skills set `disable-model-invocation: true` and ship `agents/openai.yaml` with `policy.allow_implicit_invocation: false`.
- **Atomic** skills must be listed by at least one router. An unrouted atomic skill fails the lint.
- **Niche** skills add `metadata.requires-cli: <binary>` and are never listed by a router.
- `metadata.invocation: explicit` keeps a niche skill hidden even when its CLI is on `PATH`. Use it for loaders and shortcuts that only run when the user names them.
- The base `SKILL.md` is harness-neutral: no `$ARGUMENTS`, no `${CLAUDE_*}`. Say "the invocation argument".
- Links stay inside the skill directory. Refer to another skill by name, never by path.
- Past `max_body_lines` lines, move detail into `references/` and link it.

## Harness addenda

Put harness-only text in `addenda/<harness>.md` (`claude-code`, `codex`, `pi`, `opencode`, `agy`). It is appended to the body when that harness's view is composed. Start the file with a `position: prepend` frontmatter block to put it first instead. Never branch on the harness inside the base `SKILL.md`. The Claude Code file is `claude-code.md`, never `claude.md`: on a case-insensitive filesystem that is `CLAUDE.md`, and Claude Code would load it as project memory.

## Rules that are not negotiable

1. **Nothing rewrites a skill silently.** `add`, `add --condense`, and `retune` stage proposals. A human or an explicit `--yes` applies them.
2. **Adapted material is attributed.** A skill with `metadata.origin: adapted` needs an `ATTRIBUTION.md` beside its `SKILL.md`. See [ATTRIBUTION.md](ATTRIBUTION.md).
3. **Every skill has evals.** A new or changed skill comes with at least two trigger cases in `evals/triggers/`. See [docs/evals.md](docs/evals.md).
4. **Niche stays out of the general index.** If a skill only matters when one CLI is installed, it belongs in `skills/niche/`.
5. **Prefer deleting to adding.** Before adding a skill, run `route` and `audit` to find the one it overlaps, and extend that one if it does.

## Private overlay

A private checkout with the same `skills/<tier>/` and `evals/` layout can be layered on this one with `--overlay <dir>` or `SKILLS_OVERLAY`. Its skills follow every rule here and count toward the router limit. Never name an overlay skill in this repository.

## Working here

- One focused Conventional Commit per meaningful change.
- When you change a description, rerun `eval`: descriptions are what triggers a skill.
- `data/`, `staging/`, and `dist/` are generated and ignored.
