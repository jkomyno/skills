# Phase: plan

Goal: turn an approved spec into a list of commits, each self-contained and each leaving the build green.

## Inputs

An approved spec and the current repository.

## Steps

1. Walk the spec. For each goal, find the minimum code that has to land. Look for natural units: one model, one endpoint, one component, one CLI flag.
2. Draft the commit list. Give each commit a Conventional Commits title and a one-paragraph description.
3. Check each commit:
   - It can be reverted cleanly on its own.
   - It leaves the build green: tests, linter, and type checker pass.
   - It has a done-when criterion that a command or test can verify.
4. Mark dependencies. Say which commits block which, and surface hidden coupling, such as a schema in commit 3 that code in commit 5 reads.
5. Flag risk: commits likely to grow, such as cross-cutting refactors, schema migrations, or anything on the install path.
6. Write `PLAN.md` with sections Summary, Key Decisions, Repository Layout (if it changes), Commit Plan, Test Plan, Open Questions, Out of Scope.
7. Read the plan back to the user. Call out scope you cut, decisions you guessed, and anything that surprised you.

## Output

An approved `PLAN.md` with no open questions.

## Pitfalls

- Too small: "add empty file" then "fill in file" is one unit, not two.
- Too large: "add auth with database, API, UI, and tests" is several commits.
- Hidden order: if commit N+1 needs commit N's schema, say so.
- Tests as an afterthought: "looks right" is not a done-when signal.
