# Facts ledger

The ledger is the only source of claims. The CV quotes it and the scripts read it. Keep it in the user's private repository, never in this one.

## Format

TOML, so `claim_check.py` and `oss_growth.py` can parse it with the standard library. A plain Markdown ledger also works with `claim_check.py`, which then scans its raw text for numbers and cannot tell public rows from private ones.

```toml
[[role]]
id = "acme"
employer = "Acme"
title = "Senior ML Engineer"
type = "full-time"            # full-time | contract | founder | intern | volunteer
from = 2023-03-01
to = 2025-06-30               # omit while current
url = "https://acme.dev"

[[fact]]
id = "acme-ticket-classifier"
role = "acme"
kind = "metric"               # metric | scope | adoption | release | oss-growth | talk | education | award
claim = "Fine-tuned a 7B model with LoRA on 40,000 support tickets; routing accuracy rose from 61% to 78% on a 2,000-ticket held-out set"
baseline = "61% accuracy, prompted base model"
environment = "offline"       # offline | staging | production | replay | pilot
owner = "me"                  # me | team (name the user's part in claim)
as_of = 2025-05-20
source = "https://github.com/acme/ticket-router/pull/812"
visibility = "public"         # public | private | ask
families = ["ml", "ai"]       # role families this fact speaks to: swe, platform, ai, ml, research, devtools, oss

[[fact]]
id = "acme-checkout-latency"
role = "acme"
kind = "metric"
claim = "Team cut checkout p95 from 820 ms to 140 ms at 1,200 requests/s; I designed the queue-based write path"
baseline = "820 ms p95, synchronous writes"
environment = "production"
owner = "team"
as_of = 2024-11-02
source = "internal postmortem, available on request"
visibility = "ask"
families = ["swe", "platform"]

[[package]]
registry = "npm"              # npm | pypi
name = "@acme/sdk"
role = "acme"
from = 2023-03-01             # tenure on the package, not necessarily the role
to = 2025-06-30               # omit while current
```

## Rules for rows

- One claim per row. A bullet may combine rows. A row may not combine claims.
- Every `metric` row names its baseline or denominator, its unit, its environment, and the date it was measured.
- `source` is something a reviewer can open: a PR, release note, benchmark README, dashboard export, or letter. "Memory" is a valid source only with `visibility = "ask"`, which means confirm before use.
- `owner = "team"` rows say what the user did in `claim`.
- A derived number on the CV, such as a multiple or a percentage, gets its own row or appears in the row it comes from. `claim_check.py` only knows numbers the ledger states.
- Never delete a superseded measurement. Add the new row with a later `as_of`, so old CVs stay explainable.

## Filling gaps

When a fact is missing, ask for it with STAR prompts: what was the situation and who was affected, what the user owned, what they did and which tradeoff mattered, and what result was observed, against which baseline, where. Record the answer as a row, not as CV text.
