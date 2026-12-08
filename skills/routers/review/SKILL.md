---
name: review
description: "Choose the skill for judging work before it ships: a code diff, branch, recent commits, or PR that exists, or a plan, spec, or design that does not yet. Use for \"code review\", \"have a look at this\", \"anything wrong with this\", \"safe to merge\", \"ready to ship\", \"poke holes\", \"what am I missing\", \"second opinion\"."
metadata:
  origin: original
  tags: review, quality
  routes: review-diff, review-plan
---

# Review

Reviewing is judging work someone else will rely on. The right method depends on whether the thing under review is code that exists or an intention that does not.

| When | Load |
| --- | --- |
| There is a diff, branch, commit range, or pull request to read | `review-diff` |
| There is a plan, spec, design note, or proposal and the work has not been built | `review-plan` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../review-diff/SKILL.md`. Do not guess what a route says from its name.

If the user hands over both a plan and code that implements it, review the code with `review-diff` and check it against the plan, not the other way round.

Say plainly when nothing is wrong. Do not invent findings to look thorough.

Review is read-only. Report findings and do not edit the work under review unless asked.
