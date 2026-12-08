---
name: plain-prose
description: "Edit prose to be direct: lead with the point, cut filler, hedging, and formulaic AI phrasing, prefer concrete words, keep every fact. Use for tighten, shorten, too wordy, bloated, rambling, \"make this clearer\", \"sounds like AI\", rewriting an email, a note, or a status update, or trimming a README intro or doc paragraph. Not for drafting a PR body from a diff (pr-description)."
disable-model-invocation: true
metadata:
  origin: original
  tags: writing, editing, prose
  keywords: concise, verbose, polish, proofread, copyedit, readability, wording, cut down, slop, ChatGPT, robotic, delve
---

# Plain prose

Edit so the reader gets the point in the first sentence and loses nothing.

## Steps

1. Read the text once and write down its point in one sentence. If you cannot, ask the author what they want the reader to do or know.
2. List the facts: names, numbers, dates, decisions, conditions. Every item on the list must survive the edit.
3. Move the point to the top. Background and reasons come after it.
4. Cut filler: openers ("I just wanted to reach out"), hedges ("somewhat", "it seems that", "might potentially"), and sentences that restate the previous one.
5. Cut the formulas that generated prose leans on. They are listed below.
6. Prefer the concrete. Replace "performance issues" with what happens and how often. Replace "soon" with a date or a condition.
7. Use active voice and short sentences. Put the actor and the verb close together.
8. Compare against the fact list. Restore anything lost. Then read the result once more: it should still sound like its author, not like a template.

## Example

Before:

> I just wanted to quickly reach out to let you know that we have, unfortunately, been experiencing some issues with the deployment pipeline, which may potentially cause some delays to the release that was originally planned for Thursday.

After:

> The deploy pipeline is failing, so Thursday's release may slip.

Facts kept: the pipeline, the failure, the release, Thursday, the risk of delay.

## Formulaic patterns

Each claims more than it says. Delete it or replace it with the fact behind it.

- Throat-clearing: "Let's dive in", "It's worth noting", "delve".
- Verdict fragments: "The result? Faster builds."
- A closing summary: "In summary", "Hope this helps".
- Unsupported praise: "robust", "seamless", "powerful".
- Intensifiers without a number: "significantly", "very".
- A list padded to three, or an invented contrast ("not X, but Y").

Keep a phrase that carries meaning or the author's deliberate voice.

## Rules

- Keep the author's meaning, claims, and tone of certainty. Do not turn "may" into "will" or the reverse.
- Keep code, quotes, commands, and numbers exactly as written.
- Do not add facts, examples, or opinions the author did not give.
- Show the edited text first. Add a short note only when you removed something that might matter.

## Done when

- The first sentence states the point.
- The fact list is intact.
- The text is shorter, or longer only because a vague phrase became a concrete one.

## Not this skill

Use `pr-description` to write a pull request body from a branch. Use `commit-message` for commit text.
