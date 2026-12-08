---
name: commit-message
description: "Write a Conventional Commits message for the staged change: imperative subject, a body that says why, one logical change per commit, files staged by name. Commit each green unit as you go during longer work. Use for \"commit this\", \"commit msg\", \"split into commits\", \"squash these\", \"commit often\", \"checkpoint\", or naming a commit. Not for pull request text (pr-description)."
disable-model-invocation: true
metadata:
  origin: original
  tags: git, commit, conventional-commits
  keywords: subject line, changelog, amend, reword, git log
---

# Commit message

One commit records one logical change, and its message tells a future reader why.

## Steps

1. Look before writing. Run `git status` and `git diff --staged`. If nothing is staged, read `git diff` and decide what the logical changes are.
2. If the diff holds more than one change, split it. A bug fix and a lint cleanup are two commits.
3. Stage files by name: `git add src/parser.py tests/test_parser.py`. Never `git add .` or `git add -A`; they sweep in stray files and secrets. When one file holds two changes, use `git add -p` if the harness allows interactive input.
4. Write the subject as `type(scope): summary`. Types: `feat`, `fix`, `refactor`, `perf`, `test`, `docs`, `build`, `ci`, `chore`. Use the imperative mood ("add", not "added"), at most 72 characters, no trailing period. Mark a breaking change with `!` after the type or a `BREAKING CHANGE:` footer.
5. Add a body when the reason is not obvious from the subject. Leave one blank line, wrap at 72, and say why the change is needed, what you rejected, and any constraint a reader would trip over. Do not list files; the diff does that.
6. Put issue references in a footer: `Fixes #123`.
7. Add no AI attribution. No `Co-authored-by` trailer naming an assistant, no "generated with" line.
8. Commit only when the user asked for a commit. Otherwise hand over the message. After committing, run `git show --stat` and check the file list.

## Commit as you go

When the user asks you to commit often or checkpoint during longer work:

- Commit each logical unit as soon as it is complete and the build is green: one behaviour added, one bug fixed, one rename done.
- Commit before starting anything risky, such as a cross-cutting refactor, a dependency bump, or a migration, and before switching to another part of the task.
- Never commit a red build to save progress. Finish the unit or stash it.
- When several units have piled up uncommitted, split out the finished ones in dependency order, each leaving the build green. Do not flatten them into one commit.

## Example

```text
fix(parser): reject empty duration strings

An empty string parsed as zero seconds, so a job configured with no
interval ran in a tight loop. Fail at parse time, where the config is
loaded, so every caller gets the error.

Fixes #482
```

## Stop when

The staged diff mixes unrelated changes or includes a file that looks like a secret or build output. Unstage it and ask.

## Done when

- `git log -1` shows a subject in the format above.
- `git show --stat` lists only the intended files.
- The message has no attribution trailer.

## Not this skill

Use `pr-description` for the text of a pull request that spans several commits.
