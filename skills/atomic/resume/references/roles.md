# Role families and levels

Read each JD for what the team needs delivered, then find ledger facts that prove the user already delivered it. Use the prompts as questions to the ledger, or to the user when the ledger is silent.

## Reading a JD

- Separate "you will" (the work) from "you have" (the filter). The work picks the bullets. The filter picks the summary and skills line.
- Mark each requirement must-have or nice-to-have. Phrases like "required", "you have", and a requirement repeated across sections mean must-have.
- Note the level the posting is written for, the scale cues (users, requests, data size, team count), and the domain.
- Mirror the posting's title in the positioning line only when the user has held that work, whatever their title was.
- With several JDs of one family, lead with what most of them ask. Requirements unique to one JD get space only in that JD's variant.

## Level signals

| Level | What the reader looks for | Evidence that shows it |
| --- | --- | --- |
| Senior | Owns a system end to end, ships it, and runs it | One system, its users, a measured before and after, on-call or incident outcomes |
| Staff | Changes what several teams build or how they build it | Releases or migrations led across teams, designs others adopted, tools and platforms with internal or external adoption counts, risks retired, people grown into owners |

Staff evidence is about reach. A staff bullet names who else changed course because of the user's work: teams, downstream packages, customers, or contributors. A senior CV that reads as staff is fine. A staff CV that reads as one strong IC is not.

## Families

### Software and platform engineering

Latency and throughput at a stated load, availability against an SLO, cost per request or per month, migrations finished with zero or counted regressions, build or CI time, and adoption by other teams.

Prompts: what was slow or fragile and for whom; what changed in the architecture; what the before and after was under the same load.

### Developer tools and open source

Downloads over matched windows, dependents, contributors, releases led, breaking changes shipped with a migration path, runtimes or platforms newly supported, and issue or PR throughput.

Prompts: which release or capability did the user lead; what did users stop having to do; what did downloads do during the user's tenure ([oss-growth.md](oss-growth.md)).

### AI engineering (LLM applications and agents)

Eval sets and what they measure (task completion, tool-call accuracy, pass@k, cost and latency per task), models or agents compared on the same tasks, retrieval quality (recall@k, nDCG) before and after, guardrails and their false-positive rates, context and prompt changes with measured effect, and production usage.

Prompts: how big is the eval set and how was it built; what was the baseline model or prompt; was the number offline, in a pilot, or in production; what failure mode got fixed and how was it found.

### ML engineering (training, data, and serving)

Base model and size, data size and provenance, hardware and budget, held-out metrics against a named baseline, ablations, inference latency (p50 and p95), throughput, memory, cost per thousand requests, and the reproducibility and rollout process.

Prompts: what did the user change in data, objective, or architecture; what stayed fixed; on which split and which hardware was it measured; what shipped and who uses it.

### Research engineering

Reproductions with the observed gap, experiments designed and their outcome, papers, preprints, or benchmarks with links, and tooling other researchers used.

Prompts: what question did the experiment answer; what would have changed the decision; where can a reader check it.
