---
name: safe-refactor
description: "Restructure working code without changing what it does, in small steps with tests green before and after each one. Use for renaming, extracting a function, splitting a file or module, removing duplication, flattening nested conditionals, or \"clean this up\". Not for fixing bugs or adding behaviour (debug-loop)."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: refactor, cleanup, rename, tests
  keywords: tidy, reorganise, simplify, dedupe, decompose, untangle, move code
---

# Safe refactor

A refactor changes structure and nothing else. Every step must leave the observable behaviour exactly as it was.

## Steps

1. Name the refactor in one sentence ("extract retry logic into one helper") and list what must not change: return values, errors, output formats, public names.
2. Run the tests. You need a green baseline. If they are red, stop and report; that is a different job.
3. If the area has no tests, write characterization tests first. Pin what the code does today, including odd results. Do not correct them.
   Assert on behavior through the public interface. Derive expected results from a worked example, a specification, or another independent reference.
4. Cut the work into steps small enough to review in a minute each: one rename, one extraction, one move, one signature change plus its callers.
5. For each step: make the change, run the tests and the type checker, and only continue when both are green. Checkpoint every green step so it can be reverted alone.
6. If a step goes red, revert that step. Do not fix forward. Split it into smaller steps and try again.
7. At the end, compare the public surface before and after: exports, signatures, CLI output, serialized formats, log lines other code parses. Run the full suite.

## Rules

- No drive-by fixes. A bug you find goes on a list for the user, not into this diff.
- Do not reformat lines you are not moving. Do not bump dependencies. Do not rename for taste.
- Edit a test only to follow a pure rename or move. A test that needs a changed expectation means behaviour changed.

## Stop when

- A step cannot be green after two attempts at splitting it.
- A test needs a different expected value.
- The cleanest result requires different behaviour, such as a new error or a different default.

Then stop, say which of these happened, and propose the behaviour change as its own task.

## Done when

- The full suite is green.
- The diff contains only structural changes, and each step can be reverted alone.
- Bugs found along the way are listed in your report, unfixed.

## Not this skill

Use `debug-loop` when behaviour is wrong. Use `commit-message` to write the message for each step's commit.
