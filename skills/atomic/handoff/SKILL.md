---
name: handoff
description: "Write a self-contained continuation prompt so the next agent session can pick up an unfinished task: verified state, blockers, and the single next move. Use for \"handoff\", \"what's next\", \"give me the next prompt\", \"continue this in a new session\", \"I'm running out of context\". Not for a CV (resume)."
disable-model-invocation: true
metadata:
  origin: original
  tags: session, continuation, prompt
  keywords: fresh chat, new chat, context window, compaction, pick up later, tomorrow, carry on, wrap up
---

# Handoff

Write a self-contained continuation prompt when work must continue in another session. If the requested work is complete, say so instead of inventing more work.

## Output contract

1. Start with `What's next: <tl;dr>.` State the current result and the single next move in one sentence.
2. Put the next prompt in a fenced block. Name the repository, branch, pull request, key files, verified state, blockers, and the done-when condition. Point to the repository's agent guidance file (such as `AGENTS.md`) instead of copying its conventions.
3. Add a short state block only when work remains: branch, pull request, failing checks, blockers, and files still being edited.

## Rules

- Separate what is verified from what is believed. Never report a check as passing unless it ran.
- Make shipping (publishing, merging, tagging, promoting) the next move only when implementation is complete and only that remains.
- Keep the next prompt under roughly 150 words. Link existing context when available. Ask before creating a tracked or local context file unless the user already authorized that write.
