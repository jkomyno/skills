---
name: pr-description
description: "Write a pull request description: what changed, why, how it was verified with evidence, and where reviewers should look. Follows the repository template when there is one. Use for \"PR body\", \"PR text\", \"describe this branch\", \"summarise changes for reviewers\". Not for a single commit (commit-message)."
disable-model-invocation: true
metadata:
  origin: original
  tags: git, pull-request, docs
  keywords: pull request summary, write-up, test plan, how I tested, open a PR, merge request
---

# PR description

A reviewer should know in one minute what the change is, why it exists, and where to spend their attention.

## Steps

1. Gather the facts: `git log main..HEAD`, `git diff main...HEAD --stat`, the linked issue, and the commands you ran to verify.
2. Look for a template: `.github/pull_request_template.md` or a `PULL_REQUEST_TEMPLATE` directory. If one exists, keep its headings in its order and fill every section. Remove a section only when the template says it is optional.
3. Write the title in the repository's commit style, imperative, under 72 characters. Describe the effect, not the activity.
4. Without a template, use these sections:
   - What changed: behaviour in a few sentences, not a file list.
   - Why: the problem, with a link to the issue or incident.
   - How verified: the commands you ran and what they printed.
   - Review focus: the risky part, any decision you want challenged, anything you left out on purpose.
5. Give evidence, not claims. Write "`pytest tests/parser -q`: 42 passed" instead of "tests pass". Say "Not tested: the Windows path" when that is true.
6. Cut filler: no greeting, no restating the title, no "this PR". Add no AI attribution.
7. Check the draft against the diff. Every claim must be true, and nothing significant in the diff may go unmentioned.

## Example

```text
Reject empty duration strings in the parser

An empty interval parsed as zero seconds and a job ran in a tight loop
(#482). The parser now raises on empty input.

Verified: pytest tests/parser -q (42 passed); parsing "" raises ValueError.

Review focus: the config loader in src/config.py, which used to catch
the old zero value. I removed that special case rather than keep it.
```

## Done when

- Every template heading is filled or deliberately removed.
- Verification names commands and results.
- The review-focus section points at specific files or decisions.

## Not this skill

Use `commit-message` for one commit. Use `plain-prose` to tighten text that is not a pull request.
