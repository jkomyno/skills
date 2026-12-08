---
name: ingest-skill
description: "Bring a third-party skill into this repository with the add command: stage it, read the proposal, record what was adapted, decide whether to add or condense it, then accept or reject. Use for \"import this skill\", \"grab that skill from GitHub\", \"what is in staging\". Not for writing one from scratch (author-skill)."
disable-model-invocation: true
metadata:
  origin: original
  tags: skills, import, attribution, license
  keywords: vendor, upstream, license, attribution, copy a skill
---

# Ingest skill

Nothing enters `skills/` until a person has read it. The tooling stages; you review and decide.

## Steps

1. Find the upstream license before anything else. If the source has no license, or the terms are unclear, stop. Do not copy it. Offer to write an original skill with `author-skill` from the user's own description of the job.
2. Stage it: `python3 scripts/skills_cli.py add <url-or-path>`. Add `--niche` if the skill only matters with one CLI installed, `--name N` to rename it, and `--condense` to also produce a `condense.patch` that folds its new material into the closest existing skill. This writes `staging/<name>/` and never touches `skills/`.
3. Read `staging/<name>/PROPOSAL.md`. It says which existing skills overlap and which tier fits. Then read the staged skill itself, every line.
4. Decide, in this order of preference: extend an existing skill, condense and add, add as is, reject. A third-party skill that duplicates one you have is a reject.
5. Open `staging/<name>/skill/ATTRIBUTION.md` and fill in "What was adapted": the concrete edits you made or are accepting, such as sections removed, description rewritten, paths changed. Keep the source URL and the upstream license notice.
6. List what is waiting with `python3 scripts/skills_cli.py staged`.
7. Accept with `python3 scripts/skills_cli.py accept <name>`, which asks for confirmation, or drop it with `python3 scripts/skills_cli.py reject <name>`. Pass `--yes` only when the user said to accept without asking.
8. After accepting, add the skill to a router, add trigger evals as `author-skill` describes, and run `python3 scripts/skills_cli.py attribution --check`, then lint and eval.

## Rules

- Never copy material that has no license, not even a paragraph.
- A staged skill is a proposal. Edit it under `staging/`, not under `skills/`.
- Do not hide the origin: an adapted skill sets `metadata.origin: adapted`.

## Done when

- `ATTRIBUTION.md` names the source, the license, and what was adapted.
- Attribution check, lint, and eval pass.
- The skill is routed and has trigger cases.

## Stop when

The license is missing or incompatible, or the skill cannot be made to fit without rewriting most of it. Reject it and say why.

## Not this skill

Use `author-skill` for a skill you are writing yourself.
