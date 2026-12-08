# Recorded transcript fixtures

These six sessions were captured on 2026-12-08 with the corpus at `9b6eb0d356e8685054ae14beae7460b1d12faba2`. Each started fresh in a disposable Git project with the corresponding composed skills. The prompts name the router file. The recordings show the harness reading it, picking an atomic skill, and successfully reading that skill before answering.

| Files | Harness and model | Tasks |
| --- | --- | --- |
| `recorded-claude-*.json` | Claude Code 2.1.339 with `claude-haiku-5-5` | Review a cache rollout, tighten an invoice email |
| `recorded-codex-*.json` | Codex CLI 0.174.0 with `gpt-6.2-sol` | Draft a staged commit message, tighten a status update |
| `recorded-pi-*.json` | Pi 1.8.0 with `openrouter/openai/gpt-5.4-mini` | Review a migration plan, tighten a dashboard update |

The matching [case files](../cases/) contain the exact prompts and assertions. For the commit case, commit a `report.py` containing `def title(name):` followed by an indented `return name`. Then stage a change to `return name.strip()`.

The JSON records retain the completed skill loads, tool requests, and assistant text. They omit tool output, reasoning, and provider metadata. The Codex runs also read local instructions, which appear as `<local instructions>` in the projection. The Pi migration review retried a failed read of the router from an incorrect directory. Only the successful read is marked as a skill load.

```bash
mise run eval --cases-only --transcripts evals/transcripts
mise exec -- python scripts/skills_cli.py retune --transcripts evals/transcripts
```

The capture steps are in the [eval guide](../../docs/evals.md#capture-a-run). Replay is a check of historical behavior, so record a new run to measure how a skill or harness change affects that behavior.
