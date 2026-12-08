---
name: ingest-skill
description: "Find a third-party skill for a job and bring it into this repository with the add command: search the ecosystem, vet the candidate, stage it, read the proposal, record what was adapted, decide whether to add or condense it, then accept or reject. Use for \"find a skill for X\", \"is there a skill that does X\", \"import this skill\", \"grab that skill from GitHub\", \"what is in staging\". Not for writing one from scratch (author-skill)."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: skills, import, attribution, license
  keywords: vendor, upstream, license, attribution, copy a skill, skills.sh, npx skills, search skills, discover
---

# Ingest skill

Nothing enters `skills/` until a person has read it. The tooling stages; you review and decide.

## Finding a candidate

When the user names a job rather than a source ("is there a skill for X"):

1. Check this corpus first: `python3 scripts/skills_cli.py route "<the job>"`. If a skill here already ranks first, extend it instead of importing.
2. Search the open ecosystem with `npx skills find <query>` (add `--owner <owner>` to scope it), and browse the leaderboard at https://skills.sh/, which ranks skills by installs.
3. Vet before recommending: prefer 1K+ installs and be wary under 100, prefer known publishers, check the source repository's stars and activity, and read its license. Never recommend a skill from search results alone.
4. Present each candidate with what it does, its installs and source, and its URL. Do not run `npx skills add`: it installs into the harness directly and skips review. Stage the chosen one with the steps below.

If nothing fits, offer `author-skill`.

## Steps

1. Find the upstream license before anything else. If the source has no license, or the terms are unclear, stop. Do not copy it. Offer to write an original skill with `author-skill` from the user's own description of the job.
2. Stage the source with `python3 scripts/skills_cli.py add <url-or-path>`. Use `--niche` for a CLI-specific skill, `--name N` to rename it, or `--condense` to propose additions to an existing skill. Use `--into NAME` to choose the target.
3. Read `staging/<name>/PROPOSAL.md` and the upstream material. Check whether ideas overlap in meaning, including paraphrases the lexical scan may miss.
4. For condensation, review the proposed placements and `condense.patch`. Keep or revise the suggested instructions in the staged `target/SKILL.md`. For a new skill, edit the staged `skill/SKILL.md`. Reject a duplicate.
5. In staged `skill/ATTRIBUTION.md`, record the concrete changes under "What was adapted". Keep the source URL and upstream license notice.
6. Run `python3 scripts/skills_cli.py staged` to see pending proposals.
7. Confirm with `python3 scripts/skills_cli.py accept <name>` or discard with `python3 scripts/skills_cli.py reject <name>`. Pass `--yes` only when the user asked to accept without prompting.
8. Route a new atomic skill. Add trigger evals as `author-skill` describes, then run `attribution --check`, `lint`, and `eval`.

## Rules

- Never copy material that has no license, not even a paragraph.
- A staged skill is a proposal. Edit it under `staging/`, not under `skills/`.
- Do not hide the origin: an adapted skill sets `metadata.origin: adapted`.

## Done when

- `ATTRIBUTION.md` names the source, the license, and what was adapted.
- Attribution check, lint, and eval pass.
- The skill has trigger cases, and a router names it if it is atomic.

## Stop when

The license is missing or incompatible, or the skill cannot be made to fit without rewriting most of it. Reject it and say why.

## Not this skill

Use `author-skill` for a skill you are writing yourself.
