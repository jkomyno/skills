---
name: think
description: "Pick the route for deciding what to implement and how, and for learning: deep or shallow module interfaces, testable boundaries, callers, domain terms with a glossary and ADRs, grilling a design, a CLI's subcommands, flags, exit codes, and JSON output, an agent harness with context and tools, research into how a library or service behaves from official docs, specs, and primary sources, a multi-session epic charted as decision tickets, frontend UI and UX design or critique of bland or generic screens, landing and marketing sites, dashboards, typography, colors, and motion, the tech stack, styling, CSS effect, or animation behind a website, from a URL or screenshot, or being taught, tutored, quizzed, or drilled to master a topic from what you already know. Use for \"grill me\", \"research this\", \"teach me\", \"quiz me\"."
metadata:
  origin: original
  tags: design, planning, research, ui, learning
  routes: codebase-design, domain-modeling, create-cli, agent-harness, research, wayfinder, impeccable, explain-interface, socratic-tutor
---

# Think

Decide what to build and how before writing it. Pick the one route that matches the question, load it, and follow it. Do not start designing from this file.

| When | Load |
| --- | --- |
| The shape of code: a module's interface, where its boundary goes, how to make it deeper or easier to test | `codebase-design` |
| The language of the domain: what to call things, a glossary, an ADR, or a design the user wants grilled | `domain-modeling` |
| A command-line tool's surface: subcommands, flags, help, output, exit codes, config | `create-cli` |
| An AI agent's runtime: context assembly, tools, verification, correction, evals | `agent-harness` |
| A fact the decision waits on, found in official docs, specs, or source code | `research` |
| An effort too big for one session, charted as decision tickets on the tracker | `wayfinder` |
| A frontend interface to design, redesign, critique, audit, or polish | `impeccable` |
| How someone else's website, visual effect, or animation was built, from a URL or a screenshot | `explain-interface` |
| The user asks to be taught, tutored, quizzed, or drilled on a topic | `socratic-tutor` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../codebase-design/SKILL.md`. Do not guess what a route says from its name.

Routes combine. `wayfinder` grills with `domain-modeling` and sends research tickets to `research`. A new interface designed with `codebase-design` names its concepts with `domain-modeling`.

When the code already exists and only needs to change, this is the wrong router: fixing and reshaping code belong to `build`, and reviewing a written plan belongs to `review`. A one-off "what is X" question needs no skill.
