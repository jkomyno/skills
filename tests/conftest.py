"""Shared fixtures: build a throwaway corpus on disk."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import skilllib

REPO = Path(__file__).resolve().parent.parent

OPENAI_HIDDEN = 'interface:\n  display_name: "{name}"\npolicy:\n  allow_implicit_invocation: false\n'


class CorpusBuilder:
    """Writes skills into a temporary repository root.

    Defaults produce a skill that passes the lint for its tier, so a test only
    spells out what it is about.
    """

    def __init__(self, root: Path):
        self.root = root
        for name in ("skills.toml", "harnesses.toml"):
            shutil.copy(REPO / name, root / name)
        for tier in skilllib.TIERS:
            (root / "skills" / tier).mkdir(parents=True)

    def skill(
        self,
        tier: str,
        name: str,
        *,
        description: str | None = None,
        body: str | None = None,
        metadata: dict | None = None,
        frontmatter: dict | None = None,
        hidden: bool | None = None,
        addenda: dict[str, str] | None = None,
        raw: str | None = None,
    ) -> Path:
        """Create skills/<tier>/<name>/. 'raw' writes SKILL.md verbatim instead."""
        directory = self.root / "skills" / tier / name
        directory.mkdir(parents=True, exist_ok=True)
        hidden = (tier != "routers") if hidden is None else hidden
        meta = {"origin": "original", **(metadata or {})}
        if tier == "niche":
            meta.setdefault("requires-cli", name)
        fm: dict = {
            "name": name,
            "description": description or f"Do the {name} job thoroughly. Use when someone asks for {name}.",
        }
        if hidden:
            fm["disable-model-invocation"] = True
        fm["metadata"] = meta
        fm.update(frontmatter or {})
        if body is None:
            routes = [r.strip() for r in meta.get("routes", "").split(",") if r.strip()]
            body = f"# {name}\n\n" + "\n".join(f"- Load `{r}` when it fits." for r in routes) + "\nDo the work.\n"
        (directory / "SKILL.md").write_text(raw if raw is not None else skilllib.render_skill(fm, body), "utf-8")
        if hidden:
            (directory / "agents").mkdir(exist_ok=True)
            (directory / "agents" / "openai.yaml").write_text(OPENAI_HIDDEN.format(name=name), "utf-8")
        for harness, text in (addenda or {}).items():
            (directory / "addenda").mkdir(exist_ok=True)
            (directory / "addenda" / f"{harness}.md").write_text(text, "utf-8")
        return directory

    def shared_addendum(self, tier: str, harness: str, text: str) -> Path:
        path = self.root / "skills" / "_shared" / "addenda" / tier / f"{harness}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
        return path

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
        return path

    def load(self) -> skilllib.Corpus:
        return skilllib.load_corpus(self.root)


@pytest.fixture
def builder(tmp_path: Path) -> CorpusBuilder:
    return CorpusBuilder(tmp_path)


@pytest.fixture
def small_corpus(builder: CorpusBuilder) -> CorpusBuilder:
    """Two routers, four atomic skills, one niche skill: valid as written."""
    builder.skill("routers", "review", metadata={"routes": "review-diff, review-plan", "tags": "review"},
                  description="Review code, diffs, pull requests, and plans. Use when asked to review work.")
    builder.skill("routers", "write", metadata={"routes": "commit-message, pr-description", "tags": "writing"},
                  description="Write commit messages and pull request descriptions. Use when drafting them.")
    builder.skill("atomic", "review-diff", metadata={"tags": "review, diff"},
                  description="Review a diff or pull request for bugs, regressions, and missing tests.",
                  body="# Review a diff\n\nRead every hunk. Look for bugs, regressions, and untested branches.\n")
    builder.skill("atomic", "review-plan", metadata={"tags": "review, plan"},
                  description="Review an implementation plan or spec for gaps, risks, and unstated assumptions.",
                  body="# Review a plan\n\nCheck scope, sequencing, risks, and what the plan assumes.\n")
    builder.skill("atomic", "commit-message", metadata={"tags": "git, commit"},
                  description="Write a Conventional Commits message for staged changes.",
                  body="# Commit message\n\nSummarise the staged change using Conventional Commits.\n",
                  addenda={"codex": "Request approval when the sandbox blocks git commit.\n"})
    builder.skill("atomic", "pr-description", metadata={"tags": "git, pull request"},
                  description="Draft a pull request description with summary, motivation, and test evidence.",
                  body="# PR description\n\nExplain what changed, why, and how it was verified.\n")
    builder.skill("niche", "wrangler", metadata={"requires-cli": "wrangler", "tags": "cloudflare"},
                  description="Deploy and debug Cloudflare Workers with the wrangler CLI.",
                  body="# Wrangler\n\nRun wrangler deploy. Review the diff of the config before deploying.\n")
    return builder
