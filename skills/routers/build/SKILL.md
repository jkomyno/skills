---
name: build
description: "Choose the skill for changing code: fixing a bug, error, stack trace, crash, wrong output, or failing test; simplifying or reshaping working code by renaming, extracting, splitting, or removing duplicated or copy-pasted code; or recording finished work in git with a commit message for the staged changes. Use for \"it throws\", \"times out\", \"flaky\", \"clean this up\", \"commit this\"."
metadata:
  origin: original
  tags: code, bugfix, refactor, git
  routes: debug-loop, safe-refactor, commit-message
---

# Build

Changing code is three different jobs with three different disciplines. Decide which one the task is before touching anything, then load that route and follow it. Do not start editing from this file.

| When | Load |
| --- | --- |
| Something is broken, failing, flaky, slow, or behaves differently than it should | `debug-loop` |
| The code works and should be reshaped without changing what it does | `safe-refactor` |
| The change is finished and needs to be recorded in git | `commit-message` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../debug-loop/SKILL.md`. Do not guess what a route says from its name.

When a task mixes jobs, split it. Fix the bug with `debug-loop` first, then tidy with `safe-refactor`, then commit each part separately.

If the user only says "make it better" with no symptom and no target, ask which of the three they mean.
