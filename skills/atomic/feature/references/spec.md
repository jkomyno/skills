# Phase: spec

Goal: a written spec the user approves before any code changes. A spec prevents building the wrong thing.

## Inputs

The request, the repository, and any prior conversation, issue, thread, or screenshot.

## Steps

1. Read first. Skim the README, the agent instructions file if present, and the top-level layout. Do not ask what the codebase already answers.
2. List what you still need to know to build it well:
   - Intent: what the user is trying to accomplish, and why now.
   - Constraints: time, compatibility, allowed or forbidden dependencies, platforms.
   - Audience: who uses it, whether an end user, a teammate, or another agent.
   - Scope: what is in, and what is explicitly out.
   - Success criteria: how we will know it works, such as a passing test, green CI, or a demo.
   - Rejected alternatives: what else was considered and why it lost.
3. Ask in batches of three or four focused questions, with options when there is a real choice. Do not ask one question at a time, and do not ask twelve.
4. Write the spec in `SPEC.md` or a similar local working document. Sections: Goals, Non-Goals, Constraints, Decisions, Open Questions. Open Questions must be empty before the plan phase.

## Output

A spec the user has read and confirmed. "Looks good" or an equivalent makes it stable.

## Ask or decide

Ask when a decision affects API surface, persisted data, or an external integration; when two approaches are both defensible; or when guessing wrong costs more than one commit of work.

Decide and report when it is a local naming or style choice, a default that is easy to flip, or the repository's conventions already imply the answer.

Match the cost of asking to the cost of being wrong.
