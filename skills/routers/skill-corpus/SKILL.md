---
name: skill-corpus
description: "Choose the skill for maintaining this skills repository itself: creating a new skill and picking its tier, finding or importing a third-party one, accepting or rejecting it from staging, or cleanup of old skills. Use only inside a clone of it, for \"new skill here\", \"find a skill for X\", \"import this skill\", \"grab that skill\", \"overlapping skills\", \"the corpus is bloated\", \"apply a retune proposal\"."
metadata:
  origin: original
  tags: skills, corpus, maintenance
  routes: author-skill, ingest-skill, retune
---

# Skill corpus

Relevant only inside a checkout of this skills repository. Everywhere else, ignore it.

| When | Load |
| --- | --- |
| A new skill has to be written from scratch, or an existing description or body edited | `author-skill` |
| A skill written by someone else should be found for a job, or brought in from a URL or a path | `ingest-skill` |
| The corpus should get smaller or cleaner: stale, overlapping, or unused skills | `retune` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../author-skill/SKILL.md`. Do not guess what a route says from its name.

Read AGENTS.md at the repository root before any of the three. It holds the format and the rules that are not negotiable.

Every route ends in the same two commands: `python3 scripts/skills_cli.py lint` and `python3 scripts/skills_cli.py eval`.
