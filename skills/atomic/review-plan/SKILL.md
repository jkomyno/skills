---
name: review-plan
description: "Review an implementation plan, spec, design doc, or rollout before building it: unstated assumptions, missing steps, ordering and risk, and the cheapest check that would prove it wrong. Use for \"poke holes in this plan\", \"what could go wrong\", \"what am I missing\". Not for code that exists (review-diff)."
disable-model-invocation: true
metadata:
  origin: original
  tags: review, plan, spec, risk
  keywords: proposal, RFC, architecture, approach, roadmap, migration plan, feasibility, sanity check
---

# Review plan

A plan fails where its author did not look. Find those places while changing course is cheap.

## Steps

1. Read the whole plan. Restate the goal and the success condition, one sentence each. If the plan never says how success is measured, that is your first finding.
2. List the assumptions the plan relies on without saying so: how an API behaves, how much data there is, who owns a dependency, whether a step can be undone. Mark each one verified or unverified.
3. Look for missing steps: rollback, data migration or backfill, tests, configuration and secrets, monitoring, communication to affected people, error paths.
4. Check order and dependencies. Which steps block others? Which are irreversible? Which cannot be tested until late? Move the riskiest and least certain steps earlier.
5. Run a pre-mortem. Assume the plan failed in six weeks and name the three most likely causes.
6. For each serious risk, name the cheapest check that would prove the plan wrong: a query, a grep, a ten-line prototype, a question to a named person. Prefer checks that take under an hour.
7. Write the report.

## Report format

- Verdict: go, go after fixes, or rethink.
- Findings in order of damage, each with: the problem, why it matters, and the cheapest check.
- Open questions the author must answer, if any.

Keep it to what changes a decision. Skip style comments on the document.

## Done when

- Every unverified assumption is either checked or listed with its check.
- Each serious risk has a named cheap check.
- The verdict is stated on the first line.

## Stop when

The plan is too vague to attack, for instance no goal or no steps. Say so and list the questions that would make it reviewable. Do not guess its content.

## Not this skill

Use `review-diff` once there is code to read. Reviewing the code against the plan belongs there.
