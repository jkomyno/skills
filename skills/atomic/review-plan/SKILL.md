---
name: review-plan
description: "Review an implementation plan, spec, design doc, or rollout before building it: unstated assumptions, missing steps, ordering and risk, and the cheapest check that would prove it wrong. Can also grill the user one round of questions at a time until every decision is settled. Use for \"poke holes in this plan\", \"what could go wrong\", \"what am I missing\", \"grill me\", \"stress-test my thinking\". Not for code that exists (review-diff)."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: review, plan, spec, risk, interview
  keywords: proposal, RFC, architecture, approach, roadmap, migration plan, feasibility, sanity check
---

# Review plan

A plan fails where its author did not look. Find those places while changing course is cheap.

## Steps

1. Read the whole plan. Restate the goal and the success condition, one sentence each. If the plan never says how success is measured, that is your first finding.
2. List the assumptions the plan relies on without saying so: how an API behaves, how much data there is, who owns a dependency, whether a step can be undone. Mark each one verified or unverified.
3. Look for missing steps: rollback, data migration or backfill, tests, configuration and secrets, monitoring, communication to affected people, error paths, and the inverse of each flow (install without uninstall, create without delete).
   Look for gaps in the text itself: sections that contradict each other, commands without a contract, schemas without fields, paths without expansion rules, open questions still open, and steps whose done-when cannot be verified.
   For a spec, check that goals and non-goals are both explicit, constraints are stated, the audience is named ("users" is not an answer), success is measurable, and rejected alternatives are recorded.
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

## Grill mode

When the user asks to be grilled, interviewed, or to stress-test their thinking, interview instead of reporting, until you share one understanding of the plan.

1. Map the decisions as a tree: each decision branches into the decisions that depend on it.
2. Ask in rounds. A round is the frontier: every open decision whose prerequisites are already settled. Number each question, give your recommended answer under it, and word it so "yes" accepts the recommendation. Then wait for answers.
3. A question that depends on another question still open in this round belongs to a later round.
4. Facts are your job, decisions are the user's. Look up anything the repository, docs, or tools can answer instead of asking, through a subagent with a fresh context window where the harness has one. While a lookup runs, ask the rest of the frontier; only questions downstream of it wait.
5. Recompute the frontier after each round. Finish when it is empty: every branch visited, nothing silently assumed. Do not act on the result until the user confirms you share one understanding.

## Stop when

The plan is too vague to attack, for instance no goal or no steps. Say so and list the questions that would make it reviewable. Do not guess its content.

## Not this skill

Use `review-diff` once there is code to read. Reviewing the code against the plan belongs there.
