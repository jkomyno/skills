# Overlap audit

```bash
python3 scripts/skills_cli.py audit                    # flagged pairs, plus data/overlap.html
python3 scripts/skills_cli.py audit --all              # every pair
python3 scripts/skills_cli.py audit --json             # machine-readable, nothing else on stdout
python3 scripts/skills_cli.py audit --fail-on-flagged  # exit 1 when any pair is flagged
```

The audit compares every pair of skills, niche included, so a general skill that duplicates a niche one shows up. It uses TF-IDF and cosine similarity over the standard library: no embeddings, no network.

## The two scores

Both run from 0 (no shared vocabulary) to 1 (identical). Rare words count for more than common ones, and "reviews", "reviewing", and "review" count as one word.

| Score | Compares | High means |
| --- | --- | --- |
| trigger | name, description, tags, and keywords | The two skills compete for the same prompts. A model, or `route`, may pick the wrong one. |
| body | the `SKILL.md` body | The two skills say the same thing, whatever their descriptions claim. |

## Reading the report

`data/overlap.html` (ignored by git) opens in any browser, light or dark, and loads nothing from outside. It lists the thresholds, then one row per flagged pair: both names with their tier, the two scores as bars, the terms that drive the match, the suggestion, the reason, and both descriptions side by side. A collapsed section at the bottom lists every pair. Pairs are sorted by their higher score.

Shared terms are the words with the highest combined weight in both skills. If they are generic, raise the threshold. If they are the skill's actual subject, the overlap is real.

## Suggestions

| Suggestion | Flagged when | What to do |
| --- | --- | --- |
| `merge` | body score at or above the body threshold | Fold the shorter skill (named in the reason) into the other and delete it. Move only what the longer one lacks. |
| `differentiate` | trigger score at or above the trigger threshold, body below its threshold | The content differs but the descriptions read alike. Rewrite them so each names what the other does not cover, then rerun `eval`. |
| `none` | neither | Nothing to do. |

A router and a skill it routes to always share vocabulary, so that pair is never flagged on the trigger score. It is flagged `differentiate` only when the router's body repeats the route's content. Cut the router back to when to pick each route.

## Thresholds

```toml
[audit]
trigger_threshold = 0.45
body_threshold = 0.60
```

Edit `skills.toml`, or try values for one run with `--trigger-threshold` and `--body-threshold`. Lower values flag more pairs. Change a threshold in its own commit, with the reason in the message.

## The audit only proposes

Nothing is merged, edited, or deleted. A maintainer reads the pair, decides, and makes the change. `add` runs the same comparison against a new skill before staging it, so overlap is visible before the skill enters the corpus.
