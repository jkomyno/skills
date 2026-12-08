---
name: author-skill
description: "Write a new skill in this repository, or rework an existing one: check route and audit first, pick the tier, write the description, keep the body short, add evals. Use for \"add a skill\", \"new skill for X\", \"my skill never triggers\", \"fix this description\". Not for importing someone else's skill (ingest-skill)."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: skills, authoring, evals
  keywords: SKILL.md, frontmatter, trigger, router, create a skill
---

# Author skill

Write a skill only if no existing one can be extended. AGENTS.md holds the format and the rules; this skill is the order of work.

## Steps

1. Check for an existing home. Run `python3 scripts/skills_cli.py route "<a prompt the skill should answer>"`. If a skill already answers it, extend that skill. Then run `python3 scripts/skills_cli.py audit` and read which skills compete for the same words.
2. Pick the tier. Atomic does one job and is reached through a router. Niche is tied to one CLI and lives in `skills/niche/` with `metadata.requires-cli`. A new router is almost never right; the limit is six.
3. For an atomic skill, add its name to a router's `metadata.routes` and to that router's table. An unrouted skill fails the lint.
4. Write the description. Capability first, then phrases a user would type, then what it is not for if a neighbour exists. 120 to 400 characters is enough. Quote it if it contains ": " or " #".
5. Write the body. Imperative voice, numbered steps where order matters, a "Done when" or "Stop when" section with a condition someone can check, and a "Not this skill" section naming the neighbour. Past roughly 80 lines, move detail into `references/`.
6. Add `agents/openai.yaml` for atomic and niche skills, as AGENTS.md describes.
7. Add evals. Write at least two trigger cases in `evals/triggers/` in the words of a real user, not the description's words. Add one case that belongs to the nearest neighbour. See docs/evals.md.
8. Run `python3 scripts/skills_cli.py lint`, then `python3 scripts/skills_cli.py index`, then `python3 scripts/skills_cli.py eval`.
9. If a neighbour's score dropped, fix the two descriptions. Do not lower the bar in skills.toml.

## Measuring behavior changes

Replay the same prompts and input files in fresh sessions with the same harness and model. Compare the draft with the current version of the skill, or run the baseline with the skill absent when it is new. Define the observable checks before running either version and keep the paired transcripts.

## Rules

- One skill, one job. If the description needs "and" to say what it does, split it.
- Write every word yourself. Do not paste or lightly reword another skill.
- Keep the description and the body in agreement: if you change what triggers it, rerun the evals.

## Done when

- Lint reports no errors and no warnings.
- Eval passes, and `route` ranks the new skill first for your sample prompt.
- A router lists the skill.

## Stop when

Step 1 shows an existing skill already covers the job. Extend it, or stop and tell the user.

## Not this skill

Use `ingest-skill` when the skill was written by someone else. Use `retune` to shrink the corpus.
