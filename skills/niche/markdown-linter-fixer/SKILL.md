---
name: markdown-linter-fixer
description: Fix Markdown lint findings with markdownlint-cli2. Use when asked to run markdownlint, repair Markdown formatting rules such as MD029, or verify fixes against the project's lint configuration.
disable-model-invocation: true
metadata:
  origin: adapted
  requires-cli: markdownlint-cli2
  tags: markdown, lint, documentation
---

# Markdown Linter Fixer

1. From the project root, run `markdownlint-cli2 --no-globs -- ":docs/example.md"` with the requested paths. Prefix literal paths with `:`. Use the project's existing configuration and record the rule IDs and locations.
2. When edits are requested, run `markdownlint-cli2 --fix --no-globs -- ":docs/example.md"` on those same paths. Inspect the diff and fix the remaining violations by hand while preserving the text's meaning.
3. Run the original lint command again. Report the files checked and any unresolved rule IDs.
