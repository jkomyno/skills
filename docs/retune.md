# Retune

`retune` is the periodic pruning pass. It reads the signals the toolchain already produces, proposes changes, and applies only the mechanical ones, only after you confirm. Run it every few weeks, or after a batch of new skills.

```bash
python3 scripts/skills_cli.py retune                    # report: signals, notes, numbered proposals
python3 scripts/skills_cli.py retune --json             # {"signals", "notes", "proposals"} and nothing else
python3 scripts/skills_cli.py retune --apply cut:old    # print the plan, ask, then apply
python3 scripts/skills_cli.py retune --apply cut:old --yes
python3 scripts/skills_cli.py retune --stale-days 90    # override the config for one run
python3 scripts/skills_cli.py retune --min-cases 30     # override the confidence floor for one run
python3 scripts/skills_cli.py retune --transcripts evals/transcripts
```

The exit code is 0 whether or not there are proposals. A proposal id is `<kind>:<target>`, or `<kind>:<a>+<b>` for a pair with the names sorted.

## Signals

| Signal | Source | Proposal |
| --- | --- | --- |
| Overlap | the audit, thresholds in `[audit]` | `merge` or `differentiate` for a flagged pair |
| Missing evals | fewer than `evals.min_cases_per_skill` trigger cases | `add-evals` |
| Weak description | Hit@1 below `evals.router_hit1_min` (routers) or `evals.skill_hit1_min` (others) | `rewrite-description`, with the missed prompts and what ranked instead |
| Age | no commit in more than `retune.stale_days` days (git) | `cut`, phrased as a question |
| Usage | no record in `data/usage.jsonl`, when it spans 30 days or more | `cut` |
| Niche leak | the lint's `niche-leak` problem | `move-to-niche` |

Two signals on one id become one proposal with both pieces of evidence. A skill git has no date for gets no age proposal. Routers are never proposed for a cut.

## Eval coverage and priority

**Insufficient eval coverage** lists every skill below `[retune] min_cases` (20 by default), including skills with zero cases or perfect scores on a small sample. JSON reports the threshold and counts in `signals.insufficient_eval_coverage`. Each proposal reports `case_counts` by target and sets `low_confidence` if any target falls below the floor. `[evals] min_cases_per_skill` still controls the eval gate and `add-evals` proposals.

The report puts judgment proposals with adequate coverage first. Within the same coverage band, a flagged overlap pair moves up when one target falls below its Hit@1 bar and the other ranked first on a missed prompt. The proposal records the direction and count of those misses in `evidence.eval_conflicts`. Add representative cases before relying on a low-confidence ranking. The floor measures sample size alone and can’t establish statistical significance.

Pass `--transcripts DIR` to read the saved [harness evidence](../evals/transcripts/README.md) alongside trigger results. The report counts cases by expected skill and lists failed transcript checks. A case fails if any transcript check fails, passes if at least one passes and none fail, and otherwise skips. JSON includes these outcomes in `signals.transcripts`. The trigger case counts and proposal confidence still come from the lexical evals.

## Mechanical and judgment

`cut` and `move-to-niche` are mechanical: the result is fully determined by the skill's name. The rest need judgment because the right edit depends on what the text means. `apply` prints one line saying what to do instead. After folding the shorter skill of a merge into the other, finish with `retune --apply cut:<name>`.

## Confirmation and the log

`apply` prints the exact plan first: every directory deleted or moved, every file edited, the router lines removed, and a warning for any router line that still mentions the skill. It then asks. Without `--yes` and without a terminal it changes nothing and exits 1.

A cut deletes the skill directory, its entry in each router's `metadata.routes`, the router table rows and list items that name it in backticks, its lines in `evals/triggers/*.jsonl`, and any `evals/cases/*.toml` files that expect it to rank or load. A move relocates the directory to `skills/niche/`, adds `requires-cli` when missing, drops it from routers, and rewrites its trigger cases as `niche` cases. Cutting or moving an adapted skill updates the attribution index.

Each applied proposal appends to `retune/LOG.md`: date, id, rationale, evidence, and the paths changed. Commit the log with the change. Afterwards `retune` runs the lint and prints what is still broken; run `eval` before committing.

## Optional data

- `data/usage.jsonl`: one JSON object per line, `{"skill": "<name>", "ts": "<ISO datetime>"}`. Malformed lines are skipped and counted in the notes. Usage proposals appear only when the records span at least 30 days.
- `eval --save` writes `data/runs/<stamp>.json`. The newest run is compared with the live trigger metrics and the deltas appear under `signals.trend`. No proposal comes from it.

## Not done yet

- Mentions of a cut skill outside routers, such as in another skill's body, are not searched.
