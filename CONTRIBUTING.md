# Contributing

This is a personal skills corpus with tooling that keeps it small. It accepts focused contributions: a fix, a sharper description, a harness addendum, or a skill that does a job nothing else here does. It is not a place to collect every skill that exists.

Read [AGENTS.md](AGENTS.md) first. It holds the layout, the frontmatter format, and the rules that are not negotiable. Eval details are in [docs/evals.md](docs/evals.md) and harness behavior in [docs/harnesses.md](docs/harnesses.md).

## Setup

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/). The scripts use only the standard library; `uv` installs pytest and ruff for the dev checks.

```bash
make check    # lint, attribution, evals, tests, ruff; stops at the first failure
```

## The bar for a new skill

A new skill must not overlap an existing one. Before writing anything:

1. Run `python3 scripts/skills_cli.py route "<the prompt your skill would answer>"`. If an existing skill ranks first for it, extend that skill instead.
2. Run `python3 scripts/skills_cli.py audit` and read the overlap report for the skills near yours.
3. If the skill only matters when one CLI is installed, it belongs in `skills/niche/`, never in the general index.

Prefer deleting or merging to adding.

## Writing an original skill

1. Pick the tier: `atomic` for a single job. Routers are capped at six, so a new router needs a very good reason.
2. Create `skills/atomic/<name>/SKILL.md` with `metadata.origin: original`. The name equals the directory name.
3. Write the description as capability first, then trigger phrases. Use the words people type, not the words of your skill.
4. Keep the body harness-neutral and short. Move detail into `references/`.
5. Add the skill to a router's `metadata.routes` and name it in that router's body.
6. Add `agents/openai.yaml` with `policy.allow_implicit_invocation: false`, and `disable-model-invocation: true` in the frontmatter.
7. Add at least two trigger cases in `evals/triggers/` whose answer is the skill, and one that should go to its nearest neighbour.
8. Run `make check`.

## Adapting a third-party skill

Use the add command. It stages the work and never touches `skills/`.

1. Confirm the upstream license allows redistribution and modification. Unlicensed material is linked to, not copied.
2. Run `python3 scripts/skills_cli.py add <url-or-path>`. Use `--niche` for tool-adjacent skills and `--condense` to propose additions to an existing skill. Use `--into <name>` to choose the target.
3. Read `staging/<name>/PROPOSAL.md`. For a new skill, edit the staged `skill/SKILL.md`. For condensation, read the original in `upstream/`, rewrite the ideas that fit in the body of `target/SKILL.md`, and review the diff against the current skill. The overlap score is a lexical estimate and can miss paraphrases.
4. Fill in "What was adapted" in the staged `skill/ATTRIBUTION.md`. Keep the source, license and any required `LICENSE.upstream` notice.
5. Run `python3 scripts/skills_cli.py accept <name>` to apply the reviewed change, or `reject <name>` to discard it. Run `attribution --check`, `lint`, and `eval` after accepting.

The attribution rules are in [ATTRIBUTION.md](ATTRIBUTION.md). Attribution is never removed.

## Adding a harness addendum

1. Check [docs/harnesses.md](docs/harnesses.md) for how that harness discovers and hides skills.
2. Put harness-only text in `skills/<tier>/<name>/addenda/<harness>.md`, or in `skills/_shared/addenda/<tier>/<harness>.md` for a whole tier. The harness id must exist in `harnesses.toml`.
3. Start the file with `position: prepend` frontmatter only if the text must come first.
4. Never branch on the harness inside the base `SKILL.md`.
5. Add a case file in `evals/cases/` that asserts the addendum reaches the composed text for that harness.
6. Check the result with `python3 scripts/skills_cli.py compose --harness <id> --out <dir> --dry-run`.

## Changing a description

Descriptions are what triggers a skill.

1. Change the description.
2. Run `python3 scripts/skills_cli.py eval` and compare with the run before.
3. If a neighbouring skill got worse, the two descriptions overlap. Fix the descriptions, not the bar in `skills.toml`.
4. Lower a bar only in its own commit, with the reason in the message.

## What a pull request must contain

- `make check` passes: lint, attribution, evals, tests, ruff. CI runs the same steps on Python 3.11 and 3.13.
- Trigger cases for every new skill, as described in [docs/evals.md](docs/evals.md).
- One focused Conventional Commit per change, in imperative mood.
- No generated files from `data/`, `staging/`, or `dist/`.

## What will be declined

- Niche skills in the general index, or general skills that only make sense with one CLI.
- Skills without evals.
- Material from an upstream with no license, or with terms that forbid redistribution.
- Bulk imports. Add one skill at a time, each with its reason to exist.
- A new router that raises the always-visible surface past six.
