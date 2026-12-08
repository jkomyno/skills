# Overlap audit

```bash
python3 scripts/skills_cli.py audit                    # flagged pairs, plus data/overlap.html
python3 scripts/skills_cli.py audit --all              # every pair
python3 scripts/skills_cli.py audit --json             # machine-readable, nothing else on stdout
python3 scripts/skills_cli.py audit --fail-on-flagged  # exit 1 when any pair is flagged
```

The audit compares every pair of skills, niche included, so a general skill that duplicates a niche one shows up. By default it uses TF-IDF and cosine similarity over the standard library.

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

## Optional embeddings

`route --semantic` and `audit --semantic` can use an OpenAI-compatible embeddings endpoint. For a local Ollama server with the `embeddinggemma` model installed, run the following commands. [Ollama API compatibility](https://docs.ollama.com/api/openai-compatibility#v1embeddings)

```bash
export SKILLS_EMBEDDINGS_URL=http://127.0.0.1:11434/v1/embeddings
export SKILLS_EMBEDDINGS_MODEL=embeddinggemma
mise exec -- python scripts/skills_cli.py route --semantic "scrutinize edits"
mise run audit --semantic
```

Set `SKILLS_EMBEDDINGS_API_KEY` through your credential manager if the provider requires bearer authentication. The endpoint accepts HTTPS URLs and loopback HTTP. An opted-in run can send the prompt and applicable skill content to that endpoint. Inputs are limited to 6,000 characters each. An unavailable endpoint or invalid response is reported as a command failure.

- Routing calls the endpoint when there is no lexical hit or the best hit covers fewer than half of the prompt's distinct non-stopword terms. It checks candidates in the requested tier and harness view, and restricts the text to name and description under `--surface-only`. Hits above the cosine threshold rank first and include a separate `semantic_score`.
- The audit checks eligible trigger and body overlap only for pairs left unflagged by the lexical audit. A router and one of its routes qualify only for body overlap. The report labels embedding scores and keeps the lexical scores beside them.

Both commands accept `--semantic-min-score` to set the cosine threshold (default 0.80). Calibrate this with your selected model and prompts. Default commands and CI use lexical evidence without contacting an embedding endpoint.

## The audit only proposes

Nothing is merged, edited, or deleted. A maintainer reads the pair, decides, and makes the change. `add` runs the same comparison against a new skill before staging it, so overlap is visible before the skill enters the corpus.
