# Evals

Evals exist so that changing a description, merging two skills, or cutting one is a measured decision. They run in CI on every push.

```bash
python3 scripts/skills_cli.py eval                 # everything
python3 scripts/skills_cli.py eval --triggers-only
python3 scripts/skills_cli.py eval --json --save   # archive the run under data/runs/
```

## What is measured, and what is not

The evals are deterministic. They rank skills with the same BM25 index that `route` uses, so they cost nothing and cannot flake. They measure whether the words in a skill's name, description, and body separate it from its neighbours for the prompts it should answer.

They do not measure what a model in a harness actually picks. A router that scores well here can still be ignored by a model, and the reverse. Treat a passing score as "the corpus is not confusing itself", and treat a failing score as a real defect in a description. Model-in-the-loop runs plug in through transcripts (below).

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

Graded only with a transcript: each `[[behaviors]]` entry is a regular expression checked against `<dir>/<id>.txt` or `<dir>/<id>.md` when you pass `--transcripts <dir>`. Produce those files from real agent runs in whatever harness you like. Without a transcript, behaviors are reported as skipped, never as passed.

## Adding evals when you add or change a skill

1. Add at least two trigger cases whose expected answer is the skill. Use phrasings that do not copy its description.
2. Add one case that should go to its nearest neighbour instead, so the boundary is tested from both sides.
3. If the skill has a harness addendum or a rule that must survive edits, add a case file asserting it.
4. Run `eval`. If a neighbour's score dropped, the two descriptions overlap: fix the descriptions, not the bar.

Lower a bar in `skills.toml` only in its own commit, with the reason in the message.
