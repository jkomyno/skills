---
name: review
description: "Choose the skill for judging work before it ships: a code diff, branch, recent commits, or PR that exists, or a plan, spec, or design that does not yet; a read-only audit of a whole codebase for tech debt and architecture; a security audit or pentest for vulnerabilities; or the user's saved coding preferences and habits (traits). Use for \"code review\", \"have a look at this\", \"anything wrong with this\", \"a sanity pass\", \"safe to merge\", \"ready to ship\", \"poke holes\", \"what am I missing\", \"second opinion\", \"grill me\", \"interview me\", \"is this exploitable\", \"audit the codebase\"."
metadata:
  origin: original
  tags: review, quality, audit, security
  routes: review-diff, review-plan, codebase-audit, security-audit, traits-review
---

# Review

Reviewing is judging work someone else will rely on. The right method depends on what is under review and which question the user is asking.

| When | Load |
| --- | --- |
| There is a diff, branch, commit range, or pull request to read | `review-diff` |
| There is a plan, spec, design note, or proposal and the work has not been built, or the user wants to be grilled about one | `review-plan` |
| The whole codebase, not one change, should be surveyed for improvements, tech debt, or architecture, with plans for someone else to execute | `codebase-audit` |
| The question is about security: vulnerabilities, exploitability, a pen test, or a full security audit | `security-audit` |
| The user wants the work checked against their own recorded coding preferences (traits) | `traits-review` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../review-diff/SKILL.md`. Do not guess what a route says from its name.

If the user hands over both a plan and code that implements it, review the code with `review-diff` and check it against the plan, not the other way round. A security concern inside one diff stays with `review-diff` unless the user asks for a security review.

Say plainly when nothing is wrong. Do not invent findings to look thorough.

Review is read-only. Report findings and do not edit the work under review unless asked.
