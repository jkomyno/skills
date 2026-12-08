---
name: write
description: "Choose the skill for prose other people will read: a PR description for reviewers, a CV or resume for a role, a Slack, Linear, RFC, incident, or status update for the team, a blog post, thread, or bio in my voice, a conference talk proposal, a handoff prompt for the next session, or any text, email, announcement, reply, summary, README, or doc that should be shorter and more direct. Use for \"write the PR body\", \"update my CV\", \"write it up\", \"summarise this for the team\", \"draft a blog post\", \"CFP\", \"what's next\", \"tighten this\", \"too wordy\", \"bloated\", \"rewrite this email\"."
metadata:
  origin: original
  tags: writing, prose, docs
  routes: pr-description, plain-prose, resume, comms, editorial, cfp, handoff
---

# Write

Prose has a reader who is busy. Pick the skill by what is being written.

| When | Load |
| --- | --- |
| The text is the body of a pull request, and the branch or diff is the source material | `pr-description` |
| The text is a CV or resume, usually aimed at one or more job descriptions | `resume` |
| The text is new work communication for colleagues who must act on it: a Linear or Slack update, an RFC or design note, an incident summary, a status update | `comms` |
| The text is public writing in Alberto's voice that readers will judge his thinking by: a blog post, engineering report, thread, site copy, newsletter, talk script, or bio | `editorial` |
| The text is a conference talk submission: title, abstract, outline, bio, organizer notes | `cfp` |
| The text is a prompt that lets the next agent session continue unfinished work | `handoff` |
| The text already exists, or is any other message, email, doc, or README, and should read faster | `plain-prose` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../pr-description/SKILL.md`. Do not guess what a route says from its name.

When the text is Alberto's and the audience is unclear, ask: colleagues who must act on it get `comms`, a public reader gets `editorial`. A pull request body written in his voice still follows `pr-description` for structure.

`resume` is only for a CV. Picking up unfinished work in a new session is `handoff`.

A commit message is not prose for this router. It belongs to the build router.

Lead with what the reader must do or decide, then the reasons.

Keep every fact the author supplied. Editing for speed never means dropping content.
