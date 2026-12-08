# Phase: work

Goal: execute the plan one commit at a time, verifying after each.

## Inputs

An approved `PLAN.md` and a clean working tree or an in-progress branch.

## Steps

1. Read the plan top to bottom before touching code. Check what changed in the repository since it was written.
2. Take the first unchecked commit. Do not skip ahead unless the user reordered the plan.
3. Implement it. Follow the repository's existing patterns: search for similar code before inventing, and match naming exactly.
4. Verify as you go. Run tests after each meaningful change, not only at the end. Run the type checker and linter if the repository has them.
5. Commit when the unit is complete and green, following `commit-message`.
6. Tick the commit off in the plan. If you learned something that changes a later commit, write it into the plan now.
7. Repeat until the plan is done.

## Output

Every planned commit on the branch with tests green, and the plan fully checked off.

## Pitfalls

- Resetting on autopilot. When you hit a wall, stop and read the failure. Do not `git reset --hard` to make it go away.
- Skipped tests. Restoring a skipped test is the task that never gets done.
- Drifting from the plan. A change the plan did not foresee goes into the plan first.
