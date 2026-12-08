---
name: domain-modeling
description: "Domain language and decisions: grill in rounds of numbered questions with recommended answers, sharpen fuzzy or overloaded terms against concrete scenarios, and maintain a glossary and ADRs as answers settle. Use for naming domain concepts, ubiquitous language, terminology, \"grill me\", or architecture decision records."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: domain, glossary, adr, ddd, grilling
  keywords: bounded context, DDD, stress-test, interview me, what should we call, interchangeably, pin down
---

# Domain Modeling

Actively build and sharpen the project's domain model as you design. This is the *active* discipline: challenging terms, inventing edge-case scenarios, and writing the glossary and decisions down the moment they crystallise. (Merely *reading* `GLOSSARY.md` for vocabulary is not this skill: that's a one-line habit any skill can do. This skill is for when you're changing the model, not just consuming it.)

## File structure

Most repos have a single [bounded context](https://martinfowler.com/bliki/BoundedContext.html), in the DDD sense:

```
/
├── GLOSSARY.md
├── docs/
│   └── adr/
│       ├── 0001-event-sourced-orders.md
│       └── 0002-postgres-for-write-model.md
└── src/
```

If a `GLOSSARY-MAP.md` exists at the root, the repo has multiple contexts. The map points to where each one lives:

```
/
├── GLOSSARY-MAP.md
├── docs/
│   └── adr/                          ← system-wide decisions
├── src/
│   ├── ordering/
│   │   ├── GLOSSARY.md
│   │   └── docs/adr/                 ← context-specific decisions
│   └── billing/
│       ├── GLOSSARY.md
│       └── docs/adr/
```

Create files lazily: only when you have something to write. If no `GLOSSARY.md` exists, create one when the first term is resolved. If no `docs/adr/` exists, create it when the first ADR is needed.

## Grilling

When the user wants a plan or design stress-tested, interview them relentlessly until you share one understanding, and write the domain model down as it settles.

1. Map the open questions as a design tree: every decision branches into the decisions that hang off it.
2. Ask in rounds. A round is the frontier: every question whose prerequisites are already settled. Number each question, give your recommended answer under it, and word it so "yes" accepts the recommendation. A question that depends on another one still open belongs to a later round.
3. Find facts yourself. When a question needs a fact from the code, the filesystem, or a tool, look it up (or send a subagent with a fresh context window) instead of asking. Decisions belong to the user: put each one to them and wait.
4. After each round, apply the steps below: challenge terms, update GLOSSARY.md inline, and offer an ADR when a decision meets the bar.
5. Stop when the frontier is empty and nothing is silently assumed. Do not act on the result until the user confirms you have reached a shared understanding.

## During the session

### Challenge against the glossary

When the user uses a term that conflicts with the existing language in `GLOSSARY.md`, call it out immediately. "Your glossary defines 'cancellation' as X, but you seem to mean Y. Which is it?"

### Sharpen fuzzy language

When the user uses vague or overloaded terms, propose a precise canonical term. "You're saying 'account': do you mean the Customer or the User? Those are different things."

### Discuss concrete scenarios

When domain relationships are being discussed, stress-test them with specific scenarios. Invent scenarios that probe edge cases and force the user to be precise about the boundaries between concepts.

### Cross-reference with code

When the user states how something works, check whether the code agrees. If you find a contradiction, surface it: "Your code cancels entire Orders, but you just said partial cancellation is possible. Which is right?"

### Update GLOSSARY.md inline

When a term is resolved, update `GLOSSARY.md` right there. Don't batch these up: capture them as they happen. Use the format in [references/glossary-format.md](references/glossary-format.md).

`GLOSSARY.md` should be totally devoid of implementation details. Do not treat `GLOSSARY.md` as a spec, a scratch pad, or a repository for implementation decisions. It is a glossary and nothing else.

### Offer ADRs sparingly

Only offer to create an ADR when all three are true:

1. **Hard to reverse**: the cost of changing your mind later is meaningful
2. **Surprising without context**: a future reader will wonder "why did they do it this way?"
3. **The result of a real trade-off**: there were genuine alternatives and you picked one for specific reasons

If any of the three is missing, skip the ADR. Use the format in [references/adr-format.md](references/adr-format.md).
