---
name: research
description: "Primary-source research: investigate a question in official docs, specifications, RFCs, and upstream repositories through a background subagent, then save cited findings as Markdown in the repository. Use for \"research this\", \"what does the spec say\", or fact-finding before a decision."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: research, docs, sources
  keywords: citations, sources, look up, documentation, source of truth
---

Spin up a **background agent** to do the research, so you keep working while it reads. Start it with a fresh context window. Where the harness has no background agents, do the same job inline.

Its job:

1. Investigate the question against **primary sources** (official docs, source code, specs, first-party APIs), not a secondary write-up of them. Follow every claim back to the source that owns it.
2. Write the findings to a single Markdown file, citing each claim's source.
3. Save it where the repo already keeps such notes; match the existing convention, and if there is none, put it somewhere sensible and say where.
