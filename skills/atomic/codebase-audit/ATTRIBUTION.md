# Attribution

## https://github.com/shadcn/improve/tree/cac56e1ebd3c279aa9153616cfeac7b174ab90f9/skills/improve

- upstream-name: improve
- authors: shadcn
- license: MIT
- retrieved: 2026-12-08
- commit: cac56e1ebd3c279aa9153616cfeac7b174ab90f9

### What was adapted

- Copy taken from the dotfiles vendored snapshot, which matched this commit apart from a shortened description.
- Condensed the advisor workflow (hard rules, recon, audit, vet, plans) and the invocation variants into the skill body. Renamed the `review-plan` variant to `refine` to avoid clashing with the corpus skill of that name, and moved the Claude Code sub-agent names into a harness addendum.
- Kept `references/audit-playbook.md`, `references/plan-template.md`, and `references/closing-the-loop.md` nearly verbatim; only the skill name in invocation examples changed.

## https://github.com/mattpocock/skills/tree/9169c92c5e536f285f006f878095963b4afc675e/skills/engineering/improve-codebase-architecture

- upstream-name: improve-codebase-architecture
- authors: Matt Pocock
- license: MIT
- retrieved: 2026-12-08
- commit: 9169c92c5e536f285f006f878095963b4afc675e

### What was adapted

- Copy taken from the dotfiles vendored snapshot, which predates this commit slightly.
- Condensed the explore, present, and grilling process into the Architecture pass section: hot-spot scoping, the deletion test, candidate cards with a strength rating, and the follow-up interview through the grill mode of `review-plan`.
- Kept `HTML-REPORT.md` verbatim as `references/html-report.md` and made the HTML report optional. Replaced Skill-tool calls with references to the `codebase-design` skill by name.
