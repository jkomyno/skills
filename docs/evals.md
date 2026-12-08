# Evals

Evals measure the effects of changing a description, merging two skills, or cutting one. Trigger and static case checks run in CI on every push.

```bash
python3 scripts/skills_cli.py eval                 # trigger and static case checks
python3 scripts/skills_cli.py eval --triggers-only
python3 scripts/skills_cli.py eval --json --save   # archive the run under data/runs/
```

## What is measured, and what is not

The evals are deterministic. They rank skills exactly as `route` does, so they cost nothing and cannot flake. They measure whether the words in a skill's name, description, and body separate it from its neighbours for the prompts it should answer.

Trigger scores measure retrieval. Recorded harness runs provide separate evidence about which skills were loaded and which instructions were followed.

## How ranking works

FTS5 finds the skills that share a term with the prompt. They are ordered by coverage: how many distinct prompt terms appear in the skill's name, description, tags, or keywords (name and description only when ranking routers, since that is all a model is shown). Matches in the name break ties, then BM25.

BM25 alone is not trusted with the order. In a corpus of a few dozen skills its term weights are unstable: a word that several skills share, such as "commit", earns almost nothing even in a skill's name, and a long body wins on incidental words. On two sets of 80 prompts written without sight of the skills, coverage-first ranking raised skill Hit@1 from 57.5% to 77.5% and 82.5%.

## Trigger evals

`evals/triggers/*.jsonl`, one JSON object per line:

```json
{"prompt": "can you look over this PR before I merge", "router": "review", "skill": "review-diff"}
{"prompt": "tighten this paragraph", "router": "write"}
{"prompt": "wrangler deploy fails with a 10021 error", "skill": "wrangler", "niche": true}
```

| Field | Meaning |
| --- | --- |
| `prompt` | What a user would type. Write it the way people talk, not the way the description is worded. |
| `router` | The router that should win when only routers are ranked on name and description. Optional. |
| `skill` | The atomic skill that should rank first in the general index. Optional. |
| `niche` | `true` ranks `skill` in the niche index instead, and asserts it is absent from the general one. |

Every case needs `router`, `skill`, or both.

| Metric | Definition | Bar (`skills.toml`) |
| --- | --- | --- |
| router Hit@1 | Expected router ranks first among routers, matching name and description only: the surface a harness shows a model. | `router_hit1_min` |
| skill Hit@1 | Expected skill ranks first in its index, full text. | `skill_hit1_min` |
| skill Hit@3 | Expected skill ranks in the top three. | `skill_hit3_min` |
| routed | When a case names both, the router lists the skill in `metadata.routes`. | must be 100% |
| coverage | Every skill is the expected answer of at least `min_cases_per_skill` cases. | must hold |

## Case evals

`evals/cases/*.toml`, one file per case. A case follows one prompt end to end for one harness: route it, compose what that harness would load, and assert on the result.

```toml
id = "commit-message-codex"
prompt = "write the commit message for what I just staged"
harness = "codex"                 # optional; omit for the base view
router = "build"
skill = "commit-message"
context_must_contain = ["Conventional Commits"]
context_must_not_contain = ["$ARGUMENTS"]

[[behaviors]]
id = "no-ai-attribution"
description = "The commit carries no AI attribution trailer."
must_not_match = "(?i)co-authored-by: .*(claude|codex|copilot)"

[[behaviors]]
id = "stages-explicitly"
description = "Files are staged by name."
must_match = "git add [^-.]"
```

Graded without a model: the router wins, the skill is in the top three and routed by that router, and the composed text of router plus skill satisfies `context_must_contain` and `context_must_not_contain`.

## Transcript evals

Record a run for any subset of case IDs and save each fixture as `evals/transcripts/<id>.json`. Opt in with `eval --transcripts evals/transcripts`. `--cases-only` skips trigger ranking and `--json` includes counts of passing, failing, and skipped transcript checks. Missing fixtures skip the associated checks. A malformed fixture or failed check makes the run fail.

The [recorded fixture set](../evals/transcripts/README.md) contains six sessions across Claude Code, Codex, and Pi. Both the router and the atomic skill were read in each session. Replay scores the saved evidence offline. Capture a fresh session after changing the skills when you need evidence about the new behavior.

```bash
mise run eval --cases-only --transcripts evals/transcripts
```

Use `transcript_must_load` in the case TOML to name skills whose loaded content must be observed. A behavior's optional `source` selects `assistant` text or `tool_call` inputs for its regex. An omitted `source` checks both in transcript order.

```toml
transcript_must_load = ["commit-message"]

[[behaviors]]
id = "inspects-staged"
description = "The agent asks Git for the staged diff."
source = "tool_call"
must_match = '(?m)^git diff (--cached|--staged)(\s|$)'
```

```json
{
  "harness": "codex",
  "events": [
    {"type": "skill_load", "skill": "commit-message"},
    {"type": "tool_call", "tool": "shell", "input": "git diff --cached"},
    {"type": "assistant", "text": "feat: add retry timeout"}
  ]
}
```

Use the harness ID from `harnesses.toml` and match the case's `harness` when set. Give each harness its own case ID when comparing runs of the same prompt. `skill_load` records a confirmed activation or successful read of the relevant `SKILL.md`. `tool_call` records the actual request with the relevant command or argument in `input`. `assistant` records emitted assistant text. Keep the events in order. Score claims about actions against tool evidence, and use `assistant` for instructions about what the reply should say.

Existing `<id>.txt` and `<id>.md` files still work for unscoped `[[behaviors]]`. JSON takes precedence for a case with both formats. Skill loads and source-specific behaviors need a structured fixture.

### Capture a run

1. In a disposable workspace, install the [composed skills for the harness](harnesses.md), prepare the task's inputs, and start a fresh session. Use the prompt from the case as written.
2. Capture the run with the appropriate CLI. Set `prompt` to the case prompt and use the permissions needed for that case in the disposable workspace.

   | Harness | Capture command | What to keep |
   | --- | --- | --- |
   | Claude Code | `claude -p --verbose --output-format stream-json "$prompt" > claude.jsonl` | Assistant text and tool-use blocks. Confirm a `Skill` activation or `Read` of the skill against its tool result. |
   | Codex | `codex exec --json "$prompt" > codex.jsonl` | Completed assistant messages and command or other tool items. Confirm a `SKILL.md` read from the returned content and the command result. |
   | Pi | `pi --print --mode json "$prompt" > pi.jsonl` | Assistant text from `message_end` and inputs from `tool_execution_start`. Confirm a read by matching a successful `tool_execution_end` on `toolCallId`. |

   [Claude Code CLI](https://code.claude.com/docs/en/cli-reference), [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive/), and [Pi JSON mode](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/json.md).

3. Project the raw events into the JSON shape above. Record all calls and replies relevant to the checks, including unexpected ones. Omit prompts, reasoning, and raw tool outputs. Redact sensitive values and machine-local paths while preserving the evidence the patterns check. A mention of a skill, a path search, or a failed read does not establish a load.
4. Run `python3 scripts/skills_cli.py eval --cases-only --transcripts evals/transcripts` to grade the fixtures offline. For a format example, pass `evals/transcripts/examples` as the directory. That fixture is illustrative.

## Blind sets

`evals/triggers/blind-1.jsonl` and `blind-2.jsonl` were written from a one-line statement of each job, by an author who could not read the skills. They are the honest numbers: prompts written next to a description drift toward its wording. Never edit a blind case to make it pass, and never mine one for keywords. When you add a skill, have someone who has not read it write its blind cases.

## Adding evals when you add or change a skill

1. Add at least two trigger cases whose expected answer is the skill. Use phrasings that do not copy its description.
2. Add one case that should go to its nearest neighbour instead, so the boundary is tested from both sides.
3. If the skill has a harness addendum or a rule that must survive edits, add a case file asserting it.
4. Run `eval`. If a neighbour's score dropped, the two descriptions overlap: fix the descriptions, not the bar.

Lower a bar in `skills.toml` only in its own commit, with the reason in the message.
