"""Composing the corpus into the view one harness loads."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pytest

import compose_addenda
import skilllib

NICHE = "wrangler"


def harness_of(corpus: skilllib.Corpus, harness_id: str) -> skilllib.Harness:
    return corpus.config.harnesses[harness_id]


def placed(placements: list[compose_addenda.Placement]) -> dict[str, compose_addenda.Placement]:
    return {p.skill.name: p for p in placements}


def no_cli(_name: str) -> None:
    return None


def has_cli(name: str) -> str:
    return f"/usr/bin/{name}"


def snapshot(directory: Path) -> dict[str, bytes]:
    """Every file under a directory with its bytes, keyed by relative path."""
    return {p.relative_to(directory).as_posix(): p.read_bytes() for p in sorted(directory.rglob("*")) if p.is_file()}


@pytest.fixture
def small(small_corpus, monkeypatch):
    """small_corpus with PATH lookups disabled, so a real wrangler install cannot change a result."""
    original = compose_addenda.plan
    monkeypatch.setattr(compose_addenda, "plan",
                        lambda corpus, harness, with_niche, which=no_cli: original(corpus, harness, with_niche, which))
    return small_corpus


def run_cli(root: Path, *argv: str) -> int:
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    compose_addenda.register(sub)
    args = parser.parse_args(["--root", str(root), "compose", *argv])
    return args.func(args)


# --- plan ------------------------------------------------------------------


def test_plan_shows_routers_and_hides_atomic_skills(small_corpus):
    corpus = small_corpus.load()
    by_name = placed(compose_addenda.plan(corpus, harness_of(corpus, "claude-code"), set(), which=no_cli))
    assert by_name["review"].visible and by_name["write"].visible
    assert not any(by_name[n].visible for n in ("review-diff", "review-plan", "commit-message", "pr-description"))
    assert by_name["review"].dest == "review"
    assert by_name["review-diff"].dest == "review-diff"


def test_plan_skips_niche_skill_when_its_cli_is_absent(small_corpus):
    corpus = small_corpus.load()
    by_name = placed(compose_addenda.plan(corpus, harness_of(corpus, "codex"), set(), which=no_cli))
    assert NICHE not in by_name


def test_plan_shows_niche_skill_when_its_cli_is_on_path(small_corpus):
    corpus = small_corpus.load()
    asked = []

    def which(name: str) -> str:
        asked.append(name)
        return has_cli(name)

    by_name = placed(compose_addenda.plan(corpus, harness_of(corpus, "codex"), set(), which=which))
    assert by_name[NICHE].visible
    assert "on PATH" in by_name[NICHE].reason
    assert asked == [NICHE]


def test_plan_keeps_requested_niche_skill_hidden(small_corpus):
    corpus = small_corpus.load()
    by_name = placed(compose_addenda.plan(corpus, harness_of(corpus, "codex"), {NICHE}, which=no_cli))
    assert not by_name[NICHE].visible
    assert "requested" in by_name[NICHE].reason


def test_plan_orders_routers_before_atomic_before_niche(small_corpus):
    corpus = small_corpus.load()
    tiers = [p.skill.tier for p in compose_addenda.plan(corpus, harness_of(corpus, "pi"), {NICHE}, which=no_cli)]
    assert tiers == sorted(tiers, key=skilllib.TIERS.index)


def test_plan_nests_hidden_skills_for_harness_without_hide_flag(small_corpus):
    corpus = small_corpus.load()
    agy = harness_of(corpus, "agy")
    assert agy.hide == "nest"
    by_name = placed(compose_addenda.plan(corpus, agy, {NICHE}, which=no_cli))
    assert by_name["review"].dest == "review"
    assert by_name["review-diff"].dest == "_hidden/review-diff"
    assert by_name[NICHE].dest == "_hidden/wrangler"


def test_plan_keeps_visible_niche_skill_at_top_level_when_nesting(small_corpus):
    corpus = small_corpus.load()
    by_name = placed(compose_addenda.plan(corpus, harness_of(corpus, "agy"), set(), which=has_cli))
    assert by_name[NICHE].dest == NICHE


@pytest.mark.parametrize("harness_id", ["claude-code", "codex", "pi", "opencode"])
def test_plan_does_not_nest_for_harnesses_with_a_hide_flag(small_corpus, harness_id):
    corpus = small_corpus.load()
    plan = compose_addenda.plan(corpus, harness_of(corpus, harness_id), set(), which=no_cli)
    assert all(not p.dest.startswith("_hidden/") for p in plan)


# --- render ----------------------------------------------------------------


def render_one(builder, name: str, harness_id: str, *, with_niche: set[str] | None = None, which=no_cli):
    corpus = builder.load()
    harness = harness_of(corpus, harness_id)
    placement = placed(compose_addenda.plan(corpus, harness, with_niche or set(), which=which))[name]
    return placement, compose_addenda.render(corpus, placement, harness)


def test_render_appends_the_skills_own_addendum_for_that_harness_only(small_corpus):
    _, codex = render_one(small_corpus, "commit-message", "codex")
    _, pi = render_one(small_corpus, "commit-message", "pi")
    document = codex["SKILL.md"].decode()
    assert document.rstrip().endswith("Request approval when the sandbox blocks git commit.")
    assert "addendum: skills/atomic/commit-message/addenda/codex.md" in document
    assert "Request approval" not in pi["SKILL.md"].decode()


def test_render_applies_the_shared_tier_addendum(small_corpus):
    small_corpus.shared_addendum("routers", "claude-code", "Invoke a route with /name.\n")
    _, files = render_one(small_corpus, "review", "claude-code")
    assert "Invoke a route with /name." in files["SKILL.md"].decode()
    _, other = render_one(small_corpus, "review", "codex")
    assert "Invoke a route" not in other["SKILL.md"].decode()
    _, atomic = render_one(small_corpus, "review-diff", "claude-code")
    assert "Invoke a route" not in atomic["SKILL.md"].decode()


def test_render_puts_tier_addendum_before_the_skills_own(small_corpus):
    small_corpus.shared_addendum("atomic", "codex", "Tier note.\n")
    _, files = render_one(small_corpus, "commit-message", "codex")
    document = files["SKILL.md"].decode()
    assert document.index("Tier note.") < document.index("Request approval")


def test_render_honours_position_prepend(small_corpus):
    small_corpus.skill("atomic", "review-diff", addenda={"codex": "---\nposition: prepend\n---\nRead this first.\n"},
                       description="Review a diff or pull request for bugs, regressions, and missing tests.",
                       body="# Review a diff\n\nRead every hunk.\n", metadata={"tags": "review, diff"})
    _, files = render_one(small_corpus, "review-diff", "codex")
    body = files["SKILL.md"].decode().split("\n---\n", 1)[1]
    assert body.strip().splitlines()[0].startswith("<!-- addendum")
    assert body.index("Read this first.") < body.index("Read every hunk.")


def test_render_drops_addenda_but_keeps_openai_yaml(small_corpus):
    _, files = render_one(small_corpus, "commit-message", "codex")
    assert not any(path.startswith("addenda/") for path in files)
    assert "agents/openai.yaml" in files
    assert b"allow_implicit_invocation: false" in files["agents/openai.yaml"]


def test_render_copies_supporting_files(small_corpus):
    skill_dir = small_corpus.root / "skills" / "atomic" / "review-plan"
    (skill_dir / "references").mkdir()
    (skill_dir / "references" / "checklist.md").write_text("- scope\n", "utf-8")
    _, files = render_one(small_corpus, "review-plan", "pi")
    assert files["references/checklist.md"] == b"- scope\n"


def test_render_leaves_hidden_skills_hidden(small_corpus):
    _, files = render_one(small_corpus, "review-diff", "claude-code")
    frontmatter = skilllib.parse_frontmatter(skilllib.split_frontmatter(files["SKILL.md"].decode())[0])
    assert frontmatter["disable-model-invocation"] is True


def test_render_unhides_a_visible_niche_skill(small_corpus):
    placement, files = render_one(small_corpus, NICHE, "codex", which=has_cli)
    assert placement.visible
    frontmatter = skilllib.parse_frontmatter(skilllib.split_frontmatter(files["SKILL.md"].decode())[0])
    assert "disable-model-invocation" not in frontmatter
    assert b"allow_implicit_invocation: true" in files["agents/openai.yaml"]
    assert b"allow_implicit_invocation: false" not in files["agents/openai.yaml"]


def test_render_does_not_change_the_source_skill(small_corpus):
    before = snapshot(small_corpus.root / "skills")
    render_one(small_corpus, NICHE, "codex", which=has_cli)
    assert snapshot(small_corpus.root / "skills") == before


@pytest.mark.parametrize("harness_id", ["claude-code", "codex", "pi", "opencode", "agy"])
def test_composed_skill_files_parse_with_the_strict_parser(small_corpus, harness_id):
    small_corpus.shared_addendum("routers", harness_id, "Shared router note.\n")
    corpus = small_corpus.load()
    harness = harness_of(corpus, harness_id)
    for placement in compose_addenda.plan(corpus, harness, {NICHE}, which=no_cli):
        document = compose_addenda.render(corpus, placement, harness)["SKILL.md"].decode()
        raw, body = skilllib.split_frontmatter(document)
        frontmatter = skilllib.parse_frontmatter(raw, strict=True)
        assert frontmatter["name"] == placement.skill.name
        assert body.strip()


# --- compose ---------------------------------------------------------------


def compose_into(corpus_builder, out: Path, harness_id: str = "claude-code", **kwargs):
    corpus = corpus_builder.load()
    return compose_addenda.compose(corpus, harness_of(corpus, harness_id), out, kwargs.pop("with_niche", set()),
                                   **kwargs)


def test_compose_writes_skills_and_a_manifest(small, tmp_path):
    out = tmp_path / "dist"
    placements = compose_into(small, out)
    manifest = json.loads((out / compose_addenda.MANIFEST).read_text("utf-8"))
    assert manifest["harness"] == "claude-code"
    assert manifest["skills"] == sorted(p.dest for p in placements)
    assert manifest["fingerprint"] == skilllib.fingerprint(small.root)
    assert (out / "review" / "SKILL.md").is_file()
    assert (out / "review-diff" / "agents" / "openai.yaml").is_file()
    assert not (out / NICHE).exists()


def test_compose_nests_hidden_skills_for_agy(small, tmp_path):
    out = tmp_path / "dist"
    compose_into(small, out, "agy")
    assert (out / "review" / "SKILL.md").is_file()
    assert (out / "_hidden" / "review-diff" / "SKILL.md").is_file()
    assert not (out / "review-diff").exists()


def test_compose_is_idempotent(small, tmp_path):
    out = tmp_path / "dist"
    compose_into(small, out)
    first = snapshot(out)
    compose_into(small, out)
    assert snapshot(out) == first


def test_compose_removes_a_skill_the_corpus_no_longer_has(small, tmp_path):
    out = tmp_path / "dist"
    compose_into(small, out)
    assert (out / "pr-description").is_dir()
    shutil.rmtree(small.root / "skills" / "atomic" / "pr-description")
    compose_into(small, out)
    assert not (out / "pr-description").exists()
    assert "pr-description" not in json.loads((out / compose_addenda.MANIFEST).read_text("utf-8"))["skills"]
    assert (out / "review-diff").is_dir()


def test_compose_removes_nested_skill_after_switching_harness(small, tmp_path):
    out = tmp_path / "dist"
    compose_into(small, out, "claude-code")
    compose_into(small, out, "agy")
    assert not (out / "review-diff").exists()
    assert (out / "_hidden" / "review-diff").is_dir()


def test_compose_leaves_unrelated_directories_alone(small, tmp_path):
    out = tmp_path / "dist"
    (out / "mine").mkdir(parents=True)
    (out / "mine" / "notes.txt").write_text("keep", "utf-8")
    compose_into(small, out)
    compose_into(small, out)
    assert (out / "mine" / "notes.txt").read_text("utf-8") == "keep"


def test_compose_refuses_to_overwrite_a_directory_it_did_not_create(small, tmp_path):
    out = tmp_path / "dist"
    (out / "review").mkdir(parents=True)
    (out / "review" / "SKILL.md").write_text("hand written", "utf-8")
    with pytest.raises(SystemExit) as stopped:
        compose_into(small, out)
    assert "review" in str(stopped.value)
    assert "--force" in str(stopped.value)
    assert (out / "review" / "SKILL.md").read_text("utf-8") == "hand written"
    assert not (out / compose_addenda.MANIFEST).exists()
    assert not (out / "review-diff").exists()


def test_compose_force_replaces_a_directory_it_did_not_create(small, tmp_path):
    out = tmp_path / "dist"
    (out / "review").mkdir(parents=True)
    (out / "review" / "SKILL.md").write_text("hand written", "utf-8")
    (out / "review" / "extra.txt").write_text("old", "utf-8")
    compose_into(small, out, force=True)
    assert (out / "review" / "SKILL.md").read_text("utf-8").startswith("---\n")
    assert not (out / "review" / "extra.txt").exists()


def test_compose_replaces_a_file_standing_where_a_skill_goes_only_with_force(small, tmp_path):
    out = tmp_path / "dist"
    out.mkdir()
    (out / "review").write_text("a file", "utf-8")
    with pytest.raises(SystemExit):
        compose_into(small, out)
    compose_into(small, out, force=True)
    assert (out / "review" / "SKILL.md").is_file()


def test_dry_run_writes_nothing(small, tmp_path):
    out = tmp_path / "dist"
    placements = compose_into(small, out, dry_run=True)
    assert [p.skill.name for p in placements][:2] == ["review", "write"]
    assert not out.exists()


def test_dry_run_leaves_an_existing_output_untouched(small, tmp_path):
    out = tmp_path / "dist"
    compose_into(small, out)
    before = snapshot(out)
    shutil.rmtree(small.root / "skills" / "atomic" / "pr-description")
    compose_into(small, out, dry_run=True)
    assert snapshot(out) == before


def test_dry_run_still_refuses_conflicts(small, tmp_path):
    out = tmp_path / "dist"
    (out / "review").mkdir(parents=True)
    with pytest.raises(SystemExit):
        compose_into(small, out, dry_run=True)


# --- command line ----------------------------------------------------------


def test_cli_composes_and_reports(small, tmp_path, capsys):
    out = tmp_path / "dist"
    assert run_cli(small.root, "--harness", "codex", "--out", str(out)) == 0
    text = capsys.readouterr().out
    assert "composed 6 skills for Codex CLI" in text
    assert "(2 visible to the model, 4 hidden)" in text
    assert f"skipped  {NICHE}" in text
    assert (out / "review" / "SKILL.md").is_file()


def test_cli_dry_run_writes_nothing(small, tmp_path, capsys):
    out = tmp_path / "dist"
    assert run_cli(small.root, "--harness", "codex", "--out", str(out), "--dry-run") == 0
    assert "would compose" in capsys.readouterr().out
    assert not out.exists()


def test_cli_with_niche_composes_the_requested_skill_hidden(small, tmp_path, capsys):
    out = tmp_path / "dist"
    assert run_cli(small.root, "--harness", "codex", "--out", str(out), "--with-niche", NICHE) == 0
    assert (out / NICHE / "SKILL.md").is_file()
    assert "skipped" not in capsys.readouterr().out


def test_cli_json_output_parses(small, tmp_path, capsys):
    out = tmp_path / "dist"
    assert run_cli(small.root, "--harness", "agy", "--out", str(out), "--json", "--dry-run") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["harness"] == "agy"
    assert data["dry_run"] is True
    assert data["fingerprint"] == skilllib.fingerprint(small.root)
    assert data["skipped_niche"] == [NICHE]
    by_name = {p["name"]: p for p in data["placed"]}
    assert by_name["review"]["visible"] is True
    assert by_name["review-diff"]["dest"] == "_hidden/review-diff"


def test_cli_fails_when_the_corpus_has_lint_errors(small, tmp_path, capsys):
    small.skill("atomic", "stray-skill")
    out = tmp_path / "dist"
    assert run_cli(small.root, "--harness", "codex", "--out", str(out)) == 1
    err = capsys.readouterr().err
    assert "orphan" in err
    assert "compose aborted" in err
    assert not out.exists()


def test_cli_rejects_an_unknown_harness(small, tmp_path):
    with pytest.raises(SystemExit) as stopped:
        run_cli(small.root, "--harness", "claude", "--out", str(tmp_path / "dist"))
    assert "unknown harness 'claude'" in str(stopped.value)
    assert "claude-code" in str(stopped.value)


def test_cli_rejects_an_unknown_niche_name(small, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(SystemExit) as stopped:
        run_cli(small.root, "--harness", "codex", "--out", str(out), "--with-niche", "nope")
    assert "nope" in str(stopped.value)
    assert not out.exists()


def test_cli_rejects_an_atomic_skill_given_to_with_niche(small, tmp_path):
    with pytest.raises(SystemExit):
        run_cli(small.root, "--harness", "codex", "--out", str(tmp_path / "dist"), "--with-niche", "review-diff")


def test_cli_requires_harness_and_out(small):
    with pytest.raises(SystemExit) as stopped:
        run_cli(small.root, "--harness", "codex")
    assert stopped.value.code == 2


def test_cli_refuses_to_overwrite_foreign_directories(small, tmp_path):
    out = tmp_path / "dist"
    (out / "review").mkdir(parents=True)
    with pytest.raises(SystemExit):
        run_cli(small.root, "--harness", "codex", "--out", str(out))
    assert run_cli(small.root, "--harness", "codex", "--out", str(out), "--force") == 0


# --- known defects ---------------------------------------------------------


def test_compose_does_not_delete_outside_the_output_directory(small, tmp_path):
    out = tmp_path / "dist"
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("keep", "utf-8")
    out.mkdir()
    (out / compose_addenda.MANIFEST).write_text(json.dumps({"skills": ["../victim"]}), "utf-8")
    compose_into(small, out)
    assert (victim / "keep.txt").exists()


def test_plan_keeps_an_explicit_only_niche_skill_hidden_when_its_cli_is_on_path(small_corpus):
    small_corpus.skill("niche", "loader", metadata={"requires-cli": "loader", "invocation": "explicit"})
    corpus = small_corpus.load()
    by_name = placed(compose_addenda.plan(corpus, harness_of(corpus, "claude-code"), set(), which=has_cli))
    assert not by_name["loader"].visible
    assert "explicit" in by_name["loader"].reason
    assert by_name[NICHE].visible
