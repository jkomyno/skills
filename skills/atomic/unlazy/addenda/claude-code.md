## Install the optional Claude Code Stop hook carefully

Offer the hook once when structural stop enforcement would materially help. Never install it without the user's consent:

```text
node <skill-dir>/scripts/install-hooks.mjs
```

The hook returns Claude Code's top-level `decision: "block"` response while this session's resolved pipeline has unmet gates or incomplete dispatch waves, and its progress guard releases after six no-progress blocks so it cannot block a session forever. Remove it with `--uninstall`.

Keep `.claude/settings.local.json`, `.unlazy/`, and `.unlazy-hook-state.json` untracked. A shared install embeds machine-specific absolute paths and is usually not portable; read `references/security.md` before choosing an install target and for the progress-guard details.
