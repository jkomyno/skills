---
name: pr-description
description: "Write or revise a pull request description: what changed, why, how it was verified with evidence, risk, and where reviewers should look. Follows the repository template when there is one. Use for \"PR body\", \"PR text\", \"describe this branch\", \"summarise changes for reviewers\", \"update the PR description\". Not for a single commit (commit-message)."
disable-model-invocation: true
metadata:
  origin: original
  tags: git, pull-request, docs
  keywords: pull request summary, write-up, test plan, how I tested, open a PR, merge request, rollback
---

# PR description

A reviewer should know in one minute what the change is, why it exists, and where to spend their attention. Every claim in the body traces to the diff, the issue, or a check that ran.

## Boundary

- If the repository's instructions or a repository-specific pull request skill define how bodies are written, follow them instead of this skill.
- Draft only. Change the live pull request only when the user asked for that.

## Steps

1. Gather the facts. Establish the exact base and head: for an existing pull request, use its live refs, not a stale local branch. Read `git log base..HEAD`, `git diff base...HEAD --stat`, the full diff, the linked issue, and the commands you ran to verify. Check the working tree so uncommitted work is not described as shipped.
2. Look for a template: `.github/pull_request_template.md` or a `PULL_REQUEST_TEMPLATE` directory. If one exists, keep its headings in its order and fill every section. Remove a section only when the template says it is optional.
3. Write the title in the repository's commit style, imperative, under 72 characters. Describe the effect, not the activity. Do not invent a ticket ID.
4. Without a template, choose from these sections and scale them to the change. A one-line fix can be one sentence and two bullets. Drop a section that has nothing real to say.
   - What changed: behaviour in a few sentences, not a file list. A breaking change, migration, or config change gets an explicit `Breaking:` or `Migration:` line with before-and-after usage.
   - Why: the problem, with a link to the issue or incident. When the design choice is not obvious, name the strongest rejected alternative and the constraint that ruled it out, in one sentence.
   - How verified: the commands you ran and what they printed.
   - Risk: what could break and how to roll it back, when that is not obvious.
   - Review focus: the risky part, any decision you want challenged, and what is mechanical and can be skimmed.
   - Not in this PR: deliberate omissions and follow-ups. Only real ones.
5. Give evidence, not claims. Write "`pytest tests/parser -q`: 42 passed" instead of "tests pass". Report only checks that completed. A skipped or pending check is missing evidence. Say "Not tested: the Windows path" when that is true. Before-and-after numbers carry units, input size, and the comparison basis.
6. Cut filler: no greeting, no restating the title, no "this PR", no closing summary, no praise of the approach. Use bullets for real lists, not to break up a paragraph. Keep stated uncertainty, and never present an inference as fact. Add no AI attribution.
7. Check the draft against the final committed diff. Every claim must be true, and nothing significant in the diff may go unmentioned.
8. Deliver. For a draft, return the Markdown and do not claim the pull request changed. For an authorized live update, pass the body through a file or standard input (for example `gh pr edit --body-file`), never an interpolated shell string, then read the live body back.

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
- Verification names commands and results, and only checks that completed.
- Breaking behaviour and migration steps are explicit.
- The review-focus section points at specific files or decisions.
- A live update was read back after writing.

## Not this skill

Use `commit-message` for one commit. Use `plain-prose` to tighten text that is not a pull request.
