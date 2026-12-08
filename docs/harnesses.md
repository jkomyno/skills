# Harness matrix

How each supported harness discovers and hides skills. Verified against the linked primary sources on 2026-12-08. The machine-readable version is [`harnesses.toml`](../harnesses.toml); the compose step reads it.

| Harness | id | Skill directories | Nested discovery | Hide from implicit use | Explicit invocation |
| --- | --- | --- | --- | --- | --- |
| Claude Code | `claude-code` | `~/.claude/skills`, `.claude/skills` | No, one level | `disable-model-invocation: true` | `/name` |
| Codex CLI | `codex` | `~/.agents/skills`, `.agents/skills` | Yes, up to 6 levels | `agents/openai.yaml` with `policy.allow_implicit_invocation: false` | `$name` |
| Pi | `pi` | `~/.pi/agent/skills`, `.pi/skills`, `~/.agents/skills`, `.agents/skills` | Yes | `disable-model-invocation: true` | `/skill:name` |
| OpenCode | `opencode` | `~/.config/opencode/skills`, `.opencode/skills`, `~/.agents/skills`, `.agents/skills`, `~/.claude/skills` | Yes, up to 6 levels | `disable-model-invocation: true` (or `metadata."opencode/autoinvoke": false`) | `@name` |
| Antigravity CLI | `agy` | `~/.gemini/config/skills`, `.agents/skills` | No, one level | None documented | `/name` |

## What follows from it

- **The base `SKILL.md` is portable as written.** `disable-model-invocation: true` hides a skill on Claude Code, Pi, and OpenCode, and the other harnesses ignore unknown frontmatter keys. `agents/openai.yaml` hides it on Codex and is inert elsewhere. That is why atomic and niche skills carry both, in the repository, without a build step.
- **Antigravity has no hide flag.** Its discovery is one level deep, so `compose --harness agy` writes hidden skills to `_hidden/<name>/`, one level below what it scans. Routers reach them by path; the shared router addendum for `agy` says so. They cannot be invoked with `/name` there.
- **`name` equals the directory name, lowercase with hyphens, at most 64 characters; `description` at most 1024.** Pi enforces these limits, the others recommend them. The lint enforces them everywhere.
- **Claude Code does not read `.agents/skills`.** One checkout cannot serve every harness from a single directory; compose once per harness.
- **The Claude Code id is `claude-code`, not `claude`.** macOS and Windows filesystems ignore case, so `addenda/claude.md` is `CLAUDE.md`, which Claude Code loads as project memory whenever it touches that directory. The lint rejects addenda named `claude.md`, `agents.md`, or `gemini.md`.
- **Explicit invocation syntax differs everywhere.** Base skills never mention it. It lives in the shared router addenda.

## Addenda

A harness addendum is a markdown file holding text that only one harness should read.

```text
skills/atomic/commit-message/
  SKILL.md                 # harness-neutral
  addenda/codex.md         # appended only in the Codex view
skills/_shared/addenda/routers/
  claude-code.md           # appended to every router in the Claude Code view
  agy.md                   # starts with "position: prepend": placed before the body
```

`compose --harness <id> --out <dir>` writes each skill with the tier-wide addendum and then its own addendum applied, and leaves the `addenda/` directory out of the result. The index stores both forms: `route --harness codex` also matches Codex addenda, and plain `route` never does. An installer that copies the repository as is gets the base skill, which is complete without its addenda.

Use an addendum when an instruction is wrong or meaningless elsewhere: an invocation syntax, a tool name, a sandbox rule. If the instruction is merely more useful on one harness, it belongs in the base skill.

## Sources

- Claude Code: <https://code.claude.com/docs/en/skills>
- Codex CLI: <https://developers.openai.com/codex/skills>, and `codex-rs/skills` in <https://github.com/openai/codex>
- Pi: <https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/docs/skills.md>
- OpenCode: <https://opencode.ai/docs/skills>
- Antigravity CLI: <https://antigravity.google/docs/skills/>

When a harness changes, update `harnesses.toml`, this table, and the date above in the same commit.
