---
name: lean4
description: "Load the Lean 4 theorem proving workflows only when the user names the lean4 skill. Use for \"use lean4\", proving a theorem in Lean 4, lake build errors, or eliminating sorry in a Lean project."
disable-model-invocation: true
metadata:
  origin: original
  tags: lean, lean4, theorem-proving, mathlib
  requires-cli: lake
  invocation: explicit
---

Use this skill only when the user explicitly asks for the lean4 skill in the
current session. Read `~/.local/share/lean4-skills/lean4/skills/lean4/SKILL.md`
and follow it for the requested task. Resolve its references relative to that
file. For a named workflow, also read the corresponding file under
`~/.local/share/lean4-skills/lean4/commands/`.

The portable helper runtime is at `~/.local/share/lean4-skills/lean4`.
For shell commands that need it, set `LEAN4_PLUGIN_ROOT` to that absolute path,
`LEAN4_SCRIPTS` to its `lib/scripts` directory, `LEAN4_REFS` to its
`skills/lean4/references` directory, and add its `bin` directory to PATH in
the same command. Do not assume shell environment changes persist between calls.
No upstream hooks or native plugin commands are installed.
