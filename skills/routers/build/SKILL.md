---
name: build
description: "Choose the skill for changing code: adding a feature, flag, or endpoint from spec to plan to commits; fixing a bug, error, stack trace, crash, wrong output, or failing test; simplifying or reshaping working code by renaming, extracting, splitting, or removing duplicated or copy-pasted code; removing AI slop, needless casts, and weak types; proving long work finished with completion gates; recording finished work in git with a commit message for the staged changes; or pushing a PR, fixing CI, and releasing. Use for \"implement this\", \"add support for\", \"it throws\", \"times out\", \"flaky\", \"clean this up\", \"deslop\", \"commit this\", \"ship it\"."
metadata:
  origin: original
  tags: code, feature, bugfix, refactor, git, release
  routes: feature, debug-loop, safe-refactor, no-slop, unlazy, commit-message, ship-it
---

# Build

Changing code is several jobs with different disciplines. Decide which one the task is before touching anything, then load that route and follow it. Do not start editing from this file.

| When | Load |
| --- | --- |
| New behaviour should exist: a feature, an endpoint, a flag, or executing an approved spec or plan | `feature` |
| Something is broken, failing, flaky, slow, or behaves differently than it should | `debug-loop` |
| The code works and should be reshaped without changing what it does | `safe-refactor` |
| The code works but carries low-evidence types, guards, comments, or tests, or the anti-slop lint policy should be installed | `no-slop` |
| Long or multi-part work must be proven complete with gates before anyone reports it done | `unlazy` |
| The change is finished and needs to be recorded in git, now or as you go | `commit-message` |
| The work is committed and needs pushing, a green pull request, a merge, or a release | `ship-it` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../debug-loop/SKILL.md`. Do not guess what a route says from its name.

When a task mixes jobs, split it. Fix the bug with `debug-loop` first, then tidy with `safe-refactor`, then commit each part separately. `unlazy` can wrap any of the others when the user wants proof that nothing was left half-done.

If the user only says "make it better" with no symptom and no target, ask which job they mean.
