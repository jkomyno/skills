---
name: review-diff
description: "Review a diff, branch, recent commits, or pull request that exists: read every hunk, find correctness bugs first, then regressions, missing tests, and scope creep, ranked by severity. Use for \"code review\", \"check my PR\", \"look over my changes\", \"anything wrong here\", \"safe to merge\". Not for plans or specs (review-plan)."
disable-model-invocation: true
metadata:
  origin: original
  tags: review, diff, pull-request, bugs
  keywords: MR, LGTM, approve, sign off, feedback, patch, changeset, critique
---

# Review diff

Find what will break before it ships, and report it so the author can act on it.

## Steps

1. Get the whole diff, for example `git diff main...HEAD`, or `gh pr view` and `gh pr diff` for a pull request. List the files first. Read every hunk; do not sample.
2. For each changed function, read its callers and the code around the hunk. A diff hides what the change interacts with.
3. State the intent of the change in one sentence, from the title or description. Judge the diff against that intent.
4. First pass, correctness: wrong conditions, off-by-one, empty or null input, unhandled or swallowed errors (`catch {}`, errors without the triggering context), races, leaked resources, injection, missing authorization checks, data loss, irreversible migrations. Give new input parsers, shell-outs, file writes, and credential handling a careful pass of their own.
5. Second pass, regressions: callers of changed signatures and removed exports or flags, altered defaults, removed behaviour, changed output formats, hidden coupling where this change silently needs a change elsewhere, and performance traps such as N+1 queries, synchronous I/O on a hot path, or unbounded growth.
6. Third pass, tests: is the new behaviour tested? Would a test fail if the change were reverted? Are there assertions that cannot fail?
7. Fourth pass, scope and slop: unrelated edits, debug leftovers, dead code, refactors nobody asked for, naming that drifts from the surrounding conventions, comments that restate the code, defensive checks for cases that cannot happen, and broad types where a real type exists.
8. Merge findings that share one cause, then write the report.

## Report format

Rank findings: blocker, should fix, nit. Each finding has:

- `path:line`
- What is wrong, in one sentence.
- A concrete failure scenario: "When `items` is empty, line 42 reads `items[0]` and the handler crashes."
- The smallest fix.

Quote the line you mean. If you cannot describe a scenario, ask it as a question instead of asserting a bug.

Calibrate severity honestly. If everything is a blocker, the calibration is broken; if everything is a nit, the review was not done. Skip what the project's linter and formatter already catch, and "I would have written it differently" is not a finding. No praise without specifics.

When nothing is wrong, say "No issues found" and list what you checked. Do not invent nits to look thorough.

## Done when

- Every hunk has been read.
- Every finding has a location and a scenario.
- The report ends with a one-line verdict: merge, merge after fixes, or do not merge.

Review is read-only. Do not edit the code unless asked.

## Not this skill

Use `review-plan` for a plan, spec, or proposal that has not been built.
