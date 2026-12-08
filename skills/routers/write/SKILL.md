---
name: write
description: "Choose the skill for prose other people will read: a PR description or body for reviewers, a CV or resume for a role, or any text, email, announcement, reply, summary, README, or doc that should be shorter and more direct. Use for \"write the PR body\", \"update my CV\", \"write it up\", \"summarise this for the team\", \"tighten this\", \"too wordy\", \"bloated\", \"rewrite this email\"."
metadata:
  origin: original
  tags: writing, prose, docs
  routes: pr-description, plain-prose, resume
---

# Write

Prose has a reader who is busy. Pick the skill by what is being written.

| When | Load |
| --- | --- |
| The text is the body of a pull request, and the branch or diff is the source material | `pr-description` |
| The text is a CV or resume, usually aimed at one or more job descriptions | `resume` |
| The text already exists, or is any other message, email, doc, or README, and should read faster | `plain-prose` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../pr-description/SKILL.md`. Do not guess what a route says from its name.

A commit message is not prose for this router. It belongs to the build router.

Lead with what the reader must do or decide, then the reasons.

Keep every fact the author supplied. Editing for speed never means dropping content.
