---
name: no-slop
description: "Remove slop from code: low-evidence types, guards, abstractions, comments, and tests that claim more than they prove, while keeping intent and sound code. Installs and configures an anti-slop Oxlint policy for TypeScript. Use for \"no slop\", \"deslop this\", \"this looks AI-generated\", weak TypeScript types, unknown or any all over the place, or setting up the anti-slop lint rules."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: cleanup, typescript, lint, oxlint
  keywords: type assertions, defensive checks, useless comments, vibe coded, Record, overengineered, sloppy, LLM output
---

# No slop

Treat slop as code that claims more than it proves. Remove it without flattening the author's intent or rewriting sound code for taste.

## Principles

- Preserve evidence. Keep known values, keys, invariants, and source facts visible.
- State the exact thing. Prefer domain names and direct types over generic containers and abstract labels.
- Contain uncertainty. Parse and normalize external input once per ownership boundary. Resolve process configuration at the composition root.
- Prefer direct mechanics. Make data flow, control flow, and ownership easy to follow.
- Make every layer earn its place. An abstraction, guard, test, or comment must add information or enforce a contract.

## Steps

1. Read the full target and its local conventions.
2. Identify the claims the code makes: its types, guards, names, comments, and tests.
3. Collect low-evidence candidates before changing anything.
4. Check each candidate against context. Keep intentional choices that carry meaning.
5. Make the smallest coherent edit that improves precision.
6. Verify the changed contract at its real boundary: typecheck, tests, or the caller that depends on it.
7. Report the result, the evidence, and any remaining uncertainty.

## TypeScript and the Oxlint policy

Read [TypeScript](references/typescript.md) before writing or reviewing TypeScript or JavaScript. When the task evaluates, configures, fixes, or installs the anti-slop Oxlint rules, also read [Oxlint policy](references/oxlint.md). The installer is `scripts/install.mjs`; it copies the bundled plugins from `assets/`, and `tests/` holds rule tests for the local plugin. Apply repository rules first, and use these references as strict defaults, not as permission for an unrelated rewrite.

## Guardrails

- Do not replace valid dynamic behaviour or explicit uncertainty only to satisfy a heuristic.
- Do not expand a local cleanup into a broad refactor.
- Do not invent compatibility paths, fallbacks, recovery behaviour, or defensive checks without evidence.
- Do not add tests for unchanged behaviour, trivial wiring, generated code, or implementation details.
- Do not weaken types, lint rules, assertions, or tests to make a check pass.
- Do not present a style preference as a correctness finding without evidence.

## Not this skill

Use `safe-refactor` for a structural change with no cleanup of claims, and `review-diff` to review a change without editing it.
