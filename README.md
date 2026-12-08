# skills

A small, opinionated corpus of agent skills, and the tooling that keeps it small.

Works with Claude Code, Codex, Pi, OpenCode, and Antigravity. The toolchain is Python standard library only.

## Getting Started

[Install mise](https://mise.jdx.dev/installing-mise.html), then clone the repo and install its tools.

```bash
git clone https://github.com/jkomyno/skills.git
cd skills
mise trust mise.toml
mise install python uv
mise run check
```

`mise run check` runs corpus lint, attribution checks, evals, tests, and Ruff. Run a single check with `mise run lint` or `mise run eval`.

Try routing a prompt from the repository root.

```bash
mise exec -- python scripts/skills_cli.py route "look over my branch before I merge" -k 3
```

The results show prompt term coverage and the BM25 tiebreaker. To use the skills in your agent, follow [Install into a harness](#install-into-a-harness).

## The problem

Skill collections rot in three ways.

- **Sprawl.** Every installed skill puts its description in front of the model on every turn. Sixty skills means sixty descriptions competing for one decision, most of them irrelevant to the task.
- **Overlap.** Two skills that answer the same prompt turn the choice between them into a coin flip. Nobody notices, because nothing measures it.
- **Fragmentation.** Each harness discovers, hides, and invokes skills differently. A skill written for one misbehaves quietly in the next.

## The approach

| Principle | How it is enforced |
| --- | --- |
| Progressive disclosure | At most six **routers** are visible to the model. Everything else is hidden and reached through one. The lint fails on a seventh router, and on a hidden skill no router leads to. |
| Complementary over complete | `audit` scores every pair of skills for competing descriptions and repeated content. `retune` proposes cuts and merges. |
| Tool-adjacent skills stay out of the way | Skills tied to one CLI live in `niche/`, in their own index table. They load when that CLI is installed, when named, or through `route --niche`. |
| Measure before automating | Trigger and case evals run in CI. Every skill needs cases, and every bar is written down in `skills.toml`. |
| Nothing rewrites a skill silently | `add` and `retune` stage proposals. A person, or an explicit `--yes`, applies them. |
| Borrowed work is credited | Adapted skills carry an `ATTRIBUTION.md`, and CI checks it. |
| Harness differences are explicit | Base skills are harness-neutral. Harness-only text lives in addenda, composed in per harness. |

## Layout

```text
skills/
  routers/     always visible; each one only chooses which atomic skill to load
  atomic/      one job each; hidden from the model, reached through a router
  niche/       tied to one CLI; never in the general index
  _shared/     harness addenda applied to a whole tier
evals/
  triggers/    prompt -> expected router and skill
  cases/       one prompt followed end to end, per harness
scripts/       the toolchain (skills_cli.py is the entry point)
skills.toml    every threshold the tooling enforces
harnesses.toml how each harness discovers and hides skills
```

A skill is a directory with a `SKILL.md`, plus optional `references/`, `scripts/`, and `addenda/`. No build step is needed to use one: the hide flags for every harness that has one are already in the file.

## Install into a harness

```bash
mise exec -- python scripts/skills_cli.py compose --harness claude-code --out ~/.claude/skills
mise exec -- python scripts/skills_cli.py compose --harness codex --out ~/.agents/skills
```

`compose` writes the corpus the way one harness loads it: addenda applied, hidden skills placed where that harness will not advertise them, niche skills included only when their CLI is on `PATH`. It replaces only directories it created on a previous run, and stops if anything else is in the way. Add `--dry-run` to see the plan first:

```bash
mise exec -- python scripts/skills_cli.py compose --harness agy --out dist/agy --dry-run
```

Copying skill directories by hand works too. You get the base skills without the harness addenda.

## Commands

Run these with `mise exec -- python scripts/skills_cli.py <command>`.

| Command | What it does |
| --- | --- |
| `lint` | Validates every skill: strict frontmatter, tier rules, routes, links, niche leaks. |
| `index` | Rebuilds the SQLite FTS5 index in `data/skills.db`. Other commands rebuild it themselves when it is stale. |
| `route "<prompt>"` | Ranks skills for a prompt by how many of its terms each skill covers, with BM25 breaking ties. `--niche` searches the niche index, `--harness` includes that harness's addenda. |
| `audit` | Scores every pair of skills for overlap and writes an HTML report. |
| `eval` | Runs trigger and case evals against the bars in `skills.toml`. |
| `compose` | Writes the view one harness loads. |
| `add <url-or-path>` | Stages a third-party skill with its attribution and an overlap report. `--condense` proposes additions to an existing skill. |
| `staged` / `accept` / `reject` | Lists, applies (after confirmation), or discards staged proposals. |
| `attribution` | Checks the provenance of adapted skills; `--write` regenerates the index. |
| `retune` | Reports overlap, weak evals, stale skills, and niche leaks, and proposes cuts, merges, rewrites, and moves. |

## Harnesses

| Harness | Hides a skill with | Explicit invocation |
| --- | --- | --- |
| Claude Code | `disable-model-invocation: true` | `/name` |
| Codex CLI | `agents/openai.yaml`, `policy.allow_implicit_invocation: false` | `$name` |
| Pi | `disable-model-invocation: true` | `/skill:name` |
| OpenCode | `disable-model-invocation: true` | `@name` |
| Antigravity CLI | Nothing documented; `compose` nests hidden skills below its scan depth | `/name` |

Hidden skills carry both flags in the repository, so they are hidden wherever a flag exists. The full matrix, with sources and the date it was checked, is in [docs/harnesses.md](docs/harnesses.md).

## Evals

The evals are deterministic: they rank skills exactly as `route` does, and include two prompt sets written without sight of the skills. They cost nothing, cannot flake, and catch a corpus that confuses itself, such as two descriptions fighting over one prompt or a skill no prompt reaches.

Use `eval --transcripts DIR` to grade observed skill loads, tool calls, and replies against case expectations. See [docs/evals.md](docs/evals.md) for fixture format and capture instructions.

## Adapting someone else's skill

```bash
mise exec -- python scripts/skills_cli.py add https://github.com/owner/repo/tree/main/skills/some-skill
```

This clones at a pinned commit, normalises the frontmatter, detects the license, compares the skill against the corpus, and writes `staging/some-skill/` with the candidate, its `ATTRIBUTION.md`, and a `PROPOSAL.md` that recommends accepting, condensing, or rejecting. Nothing under `skills/` changes. `accept` refuses until the attribution says what was adapted and the license is known. The policy is in [ATTRIBUTION.md](ATTRIBUTION.md).

Use `add --condense <url-or-path>` to extend an existing skill. The proposal compares upstream paragraphs and list items with the atomic corpus and highlights excerpts with low lexical overlap. Use `--into <name>` to select the target yourself. Read the preserved source in `staging/<name>/upstream/`, then put the additions you want in the staged `target/SKILL.md` and review the diff. Fill in the staged attribution and run `accept <name>` to apply your edit.

## What is in the corpus

| Router | Routes to |
| --- | --- |
| `build` | `debug-loop`, `safe-refactor`, `commit-message` |
| `review` | `review-diff`, `review-plan` |
| `write` | `pr-description`, `plain-prose` |
| `skill-corpus` | `author-skill`, `ingest-skill`, `retune` |

The on-demand skills are `wrangler` and `agent-browser`. The `commit-message` skill includes a Codex addendum.

The attribution index records two worked imports. `agent-browser` entered via `add --niche`. The paired baseline guidance in `author-skill` entered via `add --condense`. See [ATTRIBUTION.md](ATTRIBUTION.md).

## Not here yet

- **Model-in-the-loop evals.** The transcript hook exists; a runner that produces transcripts does not.
- **A statistical noise floor for retune.** Retune reads saved eval runs for a trend, and stops there.
- **Embeddings.** Overlap is TF-IDF and routing is lexical, so a prompt that shares no word with a skill's name, description, or keywords cannot reach it. Both are replaceable behind their functions.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). The short version: a new skill must not overlap an existing one, must come with evals, and must say where it came from.

## License

[MIT](LICENSE). Adapted skills keep their upstream license and notice; see [ATTRIBUTION.md](ATTRIBUTION.md).
