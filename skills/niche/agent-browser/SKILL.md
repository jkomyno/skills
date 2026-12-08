---
name: agent-browser
description: Use the installed agent-browser CLI to test web flows, inspect accessibility snapshots, and capture browser evidence. Load the usage guide from the CLI version on this machine.
disable-model-invocation: true
metadata:
  origin: adapted
  tags: browser, accessibility, web QA
  requires-cli: agent-browser
---

# Agent Browser

The installed CLI provides the guide for its own version. Load it before automating a page.

1. Run `agent-browser skills get core` for the session setup and the snapshot workflow.
2. For exploratory testing, run `agent-browser skills get dogfood` for the QA workflow.
3. Run `agent-browser skills list` to see which guides this installation provides.

Use the page's accessibility snapshot to select an element. Refresh the snapshot when navigation or a state change makes the old element references stale.
