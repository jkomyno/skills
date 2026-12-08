---
name: ship-it
description: "Get finished work merged and released: push the branch, open or update the pull request, keep it green and mergeable by fixing failing CI checks and answering review comments, then finish the release path of merge, tag, changeset, and package publication. Stops at any step that needs the user's authority. Use for \"ship it\", \"fix CI\", \"babysit this PR\", \"address the review comments\", or \"cut a release\"."
disable-model-invocation: true
metadata:
  origin: original
  tags: git, pull-request, ci, release
  keywords: CodeRabbit, merge-ready, registry, dist-tag, RC, promote, version bump, unblock PR, review threads, watch the PR
---

# Ship it

Close the gap between "done on my machine" and shipped. Local proof, hosted CI, approval, merge, tag, and publication are separate states. Never report one as another.

## Inventory

Read the current state before acting, in this order:

1. Working tree, branch, recent commits, upstream, and how far the branch is ahead of the default branch.
2. The pull request: exact head and base, checks, review state, unresolved comments, and whether it is mergeable.
3. Release state when the work is a release: changesets or release plan, source version, Git tags, registry versions and dist-tags, release artifacts, and any approval or environment gate.

## Classify every remaining step

- Authorized and reversible: scoped source fixes, changelog and version edits, release notes, commits and pushes to the pull request's own branch, and anything else the user's request and repository policy already allow.
- Needs explicit authority: pushes to the default branch, merges, first publication, promotion to a stable channel, visibility changes, deletions, public comments the user has not allowed, and any other consequential public action not yet requested.

A CLI supporting an action does not make it safe. Judge the external effect and what the user has already authorized.

## Keep the pull request green

1. Open the pull request if there is none, with its body from `pr-description`.
2. Classify each failing check before editing. Reproduce source failures with the repository's fast local checks. Leave end-to-end suites to CI unless repository guidance says otherwise.
3. Treat review comments, including bot comments such as CodeRabbit, as input, not as truth. Check each one against the code.
4. Fix one concern per commit, following `commit-message`. Draft replies to review comments; post them only when the user has allowed public comments.
5. Push only to the pull request's branch. Never push to the default branch, and never force-push over commits you do not own.
6. After every push, re-read the remote head, checks, and comments. Repeat until green and mergeable or blocked.

## Finish the release path

Do each authorized step one concern at a time. After every external action, re-read the remote state and verify the result where users consume it: the tag, the artifact, the published version and its checksum, the dist-tag. Stop at the first step that needs new authority and give the exact command or UI action for the user to approve.

## Stop when

- A comment needs a product, design, security, release, or compatibility decision from the user.
- A failure needs credentials, infrastructure access, or an external change you cannot make.
- The next step needs authority the user has not given.
- The pull request is green and mergeable under its real review and branch rules.

## Report

State what shipped, separate from what only passed locally. List commits pushed, comments resolved, current checks and review state, and the remaining human gates. End with a `What's next:` line naming the one action the user must take.

## Not this skill

Use `pr-description` for the pull request text, `commit-message` for each commit, and `review-diff` to review the change before shipping.
