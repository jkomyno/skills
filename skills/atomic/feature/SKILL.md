---
name: feature
description: "Build a feature from spec to finished code, stopping for approval between phases: write a spec, turn it into a list of green commits, then work through them in order with tests. Use for \"build this feature\", \"implement X\", \"add support for\", \"spec this out\", \"plan it out before coding\", \"execute the plan\", or a scoped addition. Not for bugs or for restructuring working code."
disable-model-invocation: true
argument-hint: "[spec|plan|work]"
metadata:
  origin: original
  tags: feature, spec, plan, implementation
  keywords: endpoint, scaffold, requirements, ticket, story, greenfield, MVP, functionality
---

# Feature

Build the right thing, then build it in steps that each leave the build green. Each phase has an input, an output, and a point where it is done. Finish one before starting the next.

| Phase | Input | Output | Done when |
| --- | --- | --- | --- |
| spec | A rough idea | A spec the user has read | Goals, non-goals, constraints, and success criteria are named; no open questions |
| plan | An approved spec | A list of commits with dependencies | Every commit is self-contained and leaves the build green |
| work | An approved plan | Commits on the branch with tests | Every planned commit has landed with tests passing |

## Pick the phase

The invocation argument, when present, names the phase. Otherwise infer it: fresh work starts at `spec`, an approved `PLAN.md` means `work`. When unsure, start at `spec`.

Read the active phase's file before doing anything else, and only that one:

- [spec](references/spec.md)
- [plan](references/plan.md)
- [work](references/work.md)

## Small changes

Skip spec and plan when the change is one scoped addition, such as a flag, a field, or a docs update, that fits in one screen of diff:

1. Read the file and its callers. Name what the change must preserve.
2. Pick one approach. Note one alternative you rejected.
3. Implement the minimum. No tidying, no error handling for cases that cannot happen.
4. Run the relevant tests; run the full suite if the change touches shared code. Try it by hand when there is a CLI or UI.
5. Update public docs, README, or CHANGELOG in the same commit.

Go back to `spec` when the change needs a schema or data migration, spreads to more than three other files, or you cannot state when it is done.

## Rules for every phase

- Say what you guessed. A guessed name, default, or structure is cheap to correct now and expensive later.
- Stay in the phase. No spec drafting during work, no coding during plan.
- `SPEC.md` and `PLAN.md` are working documents. Commit them only when the repository's convention says to.
- Tests are part of the feature. Do not skip a test "for now".
- When a plan decision proves wrong during work, update the plan before continuing. Do not hack around it.

## Not this skill

Use `debug-loop` when something is broken and `safe-refactor` to reshape code without changing behaviour. Use `commit-message` for each commit and `review-plan` to stress-test a spec or plan before building.
