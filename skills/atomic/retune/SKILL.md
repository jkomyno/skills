---
name: retune
description: "Prune this skills repository periodically with the retune command: read the report, treat each proposal as a question, prefer cutting to adding, apply one at a time, rerun evals, record why. Use for \"the corpus is bloated\", \"cleanup pass\", \"clean up old skills\", \"merge overlapping skills\", \"apply proposal 3\"."
disable-model-invocation: true
metadata:
  origin: original
  tags: skills, maintenance, pruning
  keywords: dedupe, stale, consolidate, housekeeping, overlap
---

# Retune

The corpus stays useful by getting smaller. Retune proposes; you decide, one change at a time.

## Steps

1. Record a baseline: `python3 scripts/skills_cli.py eval`. Keep its numbers.
2. Run `python3 scripts/skills_cli.py retune`. The report lists numbered proposals. Add `--json` if you need to process it.
3. Treat each proposal as a question, not an order: is this skill still needed, does it overlap another, is this description doing its job? Answer from evidence in `audit`, `route`, the eval results, and the skill's age.
4. Prefer cutting to adding. Delete an unused skill, merge duplicates, trim a long body. A proposal to add text needs a failing eval that justifies it.
5. Apply one proposal at a time. For a mechanical one, run `python3 scripts/skills_cli.py retune --apply <id>`; it asks before changing anything and records the change in `retune/LOG.md`. Pass `--yes` only when the user authorised it. Make non-mechanical changes by hand.
6. After each change, run `python3 scripts/skills_cli.py lint` and `python3 scripts/skills_cli.py eval`. If a score fell below the baseline, undo that change. Do not lower a bar to make it pass.
7. Record why. A rejected proposal and a hand edit each get a line in `retune/LOG.md` with the reason, so the next pass does not ask again.

## Rules

- One proposal per change, so a regression points at one cause.
- Never lower a threshold in `skills.toml` to get a pass.
- A skill with trigger cases that still pass is working. Age alone is not a reason to delete it.

## Done when

- Every proposal is applied, rejected, or deferred, each with a reason in `retune/LOG.md`.
- Lint passes and eval is at or above the baseline.
- The corpus has fewer or shorter skills than before, or you can say why not.

## Stop when

An eval drops and you cannot tell which change caused it. Undo changes one by one until it recovers, then report.

## Not this skill

Use `author-skill` to write a new skill, and `ingest-skill` to import one.
