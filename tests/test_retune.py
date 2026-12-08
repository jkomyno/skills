"""Tests for retune: signals become proposals, and only mechanical proposals apply."""

from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import attribution
import retune
import skilllib

UTC = datetime.UTC
NOW = datetime.datetime(2026, 12, 8, tzinfo=UTC)
TICK = chr(96)

ROUTER_BODY = (
    "# Write\n\n| When | Load |\n| --- | --- |\n"
    "| A commit message | " + TICK + "commit-message" + TICK + " |\n"
    "| A pull request | " + TICK + "pr-description" + TICK + " |\n\n"
    "Prefer " + TICK + "commit-message" + TICK + " for tiny changes.\n"
)


def ago(days: int) -> datetime.datetime:
    return NOW - datetime.timedelta(days=days)


def collect(builder, last_touched=None, now=NOW) -> dict:
    return retune.collect(builder.load(), now=now, last_touched=last_touched or (lambda skill: None))


def by_id(result: dict) -> dict[str, retune.Proposal]:
    return {p.id: p for p in result["proposals"]}


def case_lines(*cases: dict) -> str:
    return "".join(json.dumps(case) + "\n" for case in cases)


@pytest.fixture
def no_git(monkeypatch):
    monkeypatch.setattr(retune, "git_last_touched", lambda root: lambda skill: None)


# --------------------------------------------------------------------------
# Signals
# --------------------------------------------------------------------------


def test_identical_bodies_propose_a_merge_with_sorted_pair_id(small_corpus):
    body = "# Notes\n\nCapture meeting notes into decisions, owners, and deadlines for the whole team.\n"
    small_corpus.skill("atomic", "zeta-notes", body=body, description="Capture meeting notes as decisions.")
    small_corpus.skill("atomic", "alpha-notes", body=body, description="Capture meeting notes as decisions.")
    proposal = by_id(collect(small_corpus))["merge:alpha-notes+zeta-notes"]
    assert proposal.kind == "merge"
    assert proposal.targets == ("alpha-notes", "zeta-notes")
    assert not proposal.mechanical
    assert set(proposal.evidence) == {"trigger", "body", "shared_terms"}
    assert proposal.evidence["body"] >= 0.6
    json.dumps(proposal.evidence)


def test_similar_descriptions_with_different_bodies_propose_differentiate(small_corpus):
    description = "Plan database schema migrations safely, with rollbacks, backfills, and zero downtime."
    small_corpus.skill("atomic", "migrate-schema", description=description, metadata={"tags": "database, migration"},
                       body="# Schema\n\nWrite expand and contract steps. Backfill in batches. Keep a rollback.\n")
    small_corpus.skill("atomic", "migrate-database", description=description, metadata={"tags": "database, migration"},
                       body="# Database\n\nRehearse on a staging copy, time every lock, and schedule a quiet window.\n")
    proposal = by_id(collect(small_corpus))["differentiate:migrate-database+migrate-schema"]
    assert proposal.kind == "differentiate"
    assert not proposal.mechanical


def test_trigger_evals_propose_add_evals_and_rewrite_description(small_corpus):
    small_corpus.write("evals/triggers/a.jsonl", case_lines(
        {"prompt": "write the git commit message", "skill": "review-diff"},
        {"prompt": "draft the commit message for staged changes", "skill": "review-diff"},
        {"prompt": "draft a pull request description", "skill": "pr-description"},
    ))
    found = by_id(collect(small_corpus))
    assert found["add-evals:pr-description"].evidence == {"cases": 1, "min_cases": 2}
    rewrite = found["rewrite-description:review-diff"]
    assert rewrite.evidence["hit1"] == 0.0
    assert {m["prompt"] for m in rewrite.evidence["missed"]} == {
        "write the git commit message", "draft the commit message for staged changes"}
    assert all("commit-message" in m["ranked_instead"] for m in rewrite.evidence["missed"])
    assert "add-evals:review-diff" not in found
    assert not rewrite.mechanical
    assert rewrite.low_confidence
    assert rewrite.case_counts == {"review-diff": 2}


def test_overlap_requires_coverage_for_each_target(small_corpus):
    body = "# Notes\n\nCapture meeting notes with decisions, owners, and deadlines.\n"
    small_corpus.skill("atomic", "alpha-notes", body=body)
    small_corpus.skill("atomic", "zeta-notes", body=body)
    small_corpus.write("evals/triggers/a.jsonl", case_lines(
        {"prompt": "alpha notes from this meeting", "skill": "alpha-notes"},
        {"prompt": "capture alpha notes for the team", "skill": "alpha-notes"},
    ))
    corpus = small_corpus.load()
    corpus.config.data["retune"]["min_cases"] = 2
    result = retune.collect(corpus, now=NOW, last_touched=lambda skill: None)
    merge = by_id(result)["merge:alpha-notes+zeta-notes"]
    assert merge.case_counts == {"alpha-notes": 2, "zeta-notes": 0}
    assert merge.low_confidence
    coverage = result["signals"]["insufficient_eval_coverage"]
    assert coverage["min_cases"] == 2
    assert coverage["skills"]["zeta-notes"] == 0
    assert "alpha-notes" not in coverage["skills"]


def test_retune_prioritizes_overlap_with_evidence_of_pair_confusion(small_corpus):
    for topic in ("agenda", "minutes"):
        body = f"# {topic}\n\nCapture {topic} with decisions, owners, and deadlines.\n"
        for suffix in ("draft", "final"):
            small_corpus.skill("atomic", f"{topic}-{suffix}", body=body,
                               description=f"Capture the {suffix} meeting {topic} for the whole team.")
    small_corpus.write("evals/triggers/a.jsonl", case_lines(
        {"prompt": "capture the agenda draft", "skill": "agenda-draft"},
        {"prompt": "capture the agenda final", "skill": "agenda-final"},
        {"prompt": "capture the minutes final", "skill": "minutes-final"},
        {"prompt": "capture the final meeting minutes", "skill": "minutes-draft"},
    ))
    corpus = small_corpus.load()
    corpus.config.data["retune"]["min_cases"] = 1
    result = retune.collect(corpus, now=NOW, last_touched=lambda skill: None)
    merges = [p for p in result["proposals"] if p.kind == "merge"]
    assert [p.id for p in merges][:2] == ["merge:minutes-draft+minutes-final", "merge:agenda-draft+agenda-final"]
    assert merges[0].evidence["eval_conflicts"] == [{
        "expected": "minutes-draft", "ranked_first": "minutes-final", "misses": 1, "hit1": 0.0,
    }]
    assert not merges[0].low_confidence
    assert not merges[1].evidence.get("eval_conflicts")


def test_router_below_its_bar_is_rewritten(small_corpus):
    small_corpus.write("evals/triggers/a.jsonl", case_lines(
        {"prompt": "draft a pull request description", "router": "review"},
        {"prompt": "write a commit message", "router": "review"},
    ))
    assert "rewrite-description:review" in by_id(collect(small_corpus))


def test_untouched_skill_becomes_a_cut_question(small_corpus):
    touched = {"review-diff": ago(400), "review-plan": ago(10), "review": ago(900)}
    result = collect(small_corpus, last_touched=lambda skill: touched.get(skill.name))
    found = by_id(result)
    cut = found["cut:review-diff"]
    assert cut.mechanical
    assert cut.evidence == {"last_touched": ago(400).date().isoformat(), "days": 400}
    assert "untouched for 400 days: confirm it is still right, or cut it" in cut.rationale
    assert "cut:review-plan" not in found
    assert "cut:commit-message" not in found
    assert result["signals"]["stale_skills"] == 1


def test_routers_are_never_cut(small_corpus):
    result = collect(small_corpus, last_touched=lambda skill: ago(5000))
    small_corpus.write("data/usage.jsonl", json.dumps({"skill": "x", "ts": "2026-01-01T00:00:00Z"}) + "\n"
                       + json.dumps({"skill": "x", "ts": "2026-06-01T00:00:00Z"}) + "\n")
    with_usage = collect(small_corpus, last_touched=lambda skill: ago(5000))
    for found in (result, with_usage):
        assert "cut:review" not in by_id(found)
        assert "cut:write" not in by_id(found)
        assert "cut:review-diff" in by_id(found)


def test_stale_days_comes_from_config(small_corpus):
    corpus = small_corpus.load()
    corpus.config.data["retune"]["stale_days"] = 30
    result = retune.collect(corpus, now=NOW, last_touched=lambda skill: ago(40))
    assert "cut:review-diff" in by_id(result)


def test_two_signals_on_one_id_merge_into_one_proposal(small_corpus):
    small_corpus.write("data/usage.jsonl", json.dumps({"skill": "review-plan", "ts": "2026-01-01T00:00:00Z"}) + "\n"
                       + json.dumps({"skill": "review-plan", "ts": "2026-06-01T00:00:00Z"}) + "\n")
    result = collect(small_corpus, last_touched=lambda skill: ago(400))
    cuts = [p for p in result["proposals"] if p.id == "cut:review-diff"]
    assert len(cuts) == 1
    assert {"last_touched", "days", "usage_records", "usage_window_days"} <= set(cuts[0].evidence)
    assert "untouched for 400 days" in cuts[0].rationale
    assert "never used" in cuts[0].rationale


def test_missing_data_hooks_leave_notes(small_corpus):
    result = collect(small_corpus)
    assert "no usage data (data/usage.jsonl); usage-based proposals skipped" in result["notes"]
    assert "no saved eval run (eval --save); trend skipped" in result["notes"]
    assert "trend" not in result["signals"]


def test_usage_needs_a_thirty_day_span(small_corpus):
    lines = [{"skill": "review-diff", "ts": "2026-11-01T00:00:00Z"},
             {"skill": "review-diff", "ts": "2026-11-20T00:00:00Z"}]
    small_corpus.write("data/usage.jsonl", case_lines(*lines))
    result = collect(small_corpus)
    assert not [p for p in result["proposals"] if p.kind == "cut"]
    assert any("need at least 30" in note for note in result["notes"])


def test_usage_proposes_cutting_skills_never_used(small_corpus):
    lines = [{"skill": "review-diff", "ts": "2026-10-01T00:00:00Z"},
             {"skill": "review-diff", "ts": "2026-11-15T00:00:00Z"}]
    small_corpus.write("data/usage.jsonl", case_lines(*lines) + "not json\n" + json.dumps({"skill": 3}) + "\n\n")
    result = collect(small_corpus)
    cuts = {p.id: p for p in result["proposals"] if p.kind == "cut"}
    assert set(cuts) == {"cut:review-plan", "cut:commit-message", "cut:pr-description", "cut:wrangler"}
    assert cuts["cut:review-plan"].evidence == {"usage_records": 0, "usage_window_days": 45}
    assert "2 malformed line(s) skipped in data/usage.jsonl" in result["notes"]


def test_niche_leak_proposes_a_move(small_corpus):
    small_corpus.skill("atomic", "aws-s3", metadata={"tags": "storage"})
    result = collect(small_corpus)
    proposal = by_id(result)["move-to-niche:aws-s3"]
    assert proposal.mechanical
    assert proposal.targets == ("aws-s3",)
    assert result["signals"]["leaks"] == 1


def test_trend_compares_the_newest_saved_run(small_corpus):
    small_corpus.write("data/runs/20260101T000000Z.json", json.dumps({"triggers": {"router_hit1": 0.1}}))
    saved = {"triggers": {"router_hit1": 0.5, "skill_hit1": None, "skill_hit3": 0.25}}
    small_corpus.write("data/runs/20260201T000000Z.json", json.dumps(saved))
    small_corpus.write("evals/triggers/a.jsonl", case_lines(
        {"prompt": "review this diff for bugs", "router": "review", "skill": "review-diff"}))
    result = collect(small_corpus)
    trend = result["signals"]["trend"]
    assert trend["run"] == "20260201T000000Z.json"
    assert trend["router_hit1"] == {"previous": 0.5, "current": 1.0, "delta": 0.5}
    assert trend["skill_hit1"]["previous"] is None and trend["skill_hit1"]["delta"] is None
    assert trend["skill_hit3"]["delta"] == 0.75
    assert "no saved eval run (eval --save); trend skipped" not in result["notes"]
    assert not [p for p in result["proposals"] if "trend" in p.id]


def test_proposals_sort_mechanical_last_by_kind_then_id(small_corpus):
    small_corpus.skill("atomic", "aws-s3")
    small_corpus.write("evals/triggers/a.jsonl", case_lines({"prompt": "review a diff", "skill": "review-diff"}))
    result = collect(small_corpus, last_touched=lambda skill: ago(400))
    order = [(p.mechanical, retune.KINDS.index(p.kind), p.id) for p in result["proposals"]]
    assert order == sorted(order)
    assert result["proposals"][-1].kind == "cut"
    kinds = [p.kind for p in result["proposals"]]
    assert kinds.index("add-evals") < kinds.index("move-to-niche") < kinds.index("cut")


def test_git_last_touched_reads_the_last_commit_date(small_corpus, tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    skill = small_corpus.load().get("review-diff")
    lookup = retune.git_last_touched(small_corpus.root)
    assert lookup(skill) is None
    env = {"GIT_COMMITTER_DATE": "2026-01-02T03:04:05+00:00", "GIT_AUTHOR_DATE": "2026-01-02T03:04:05+00:00",
           "PATH": shutil.which("git").rsplit("/", 1)[0], "HOME": str(tmp_path)}
    config = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q"], cwd=small_corpus.root, check=True, env=env)
    subprocess.run(["git", "add", "skills"], cwd=small_corpus.root, check=True, env=env)
    subprocess.run(["git", *config, "commit", "-qm", "x"], cwd=small_corpus.root, check=True, env=env)
    assert lookup(skill) == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert lookup(small_corpus.load().get("wrangler")) is not None


# --------------------------------------------------------------------------
# Applying
# --------------------------------------------------------------------------


@pytest.fixture
def cuttable(small_corpus):
    small_corpus.skill("routers", "write", metadata={"routes": "commit-message, pr-description", "tags": "writing"},
                       description="Write commit messages and pull request descriptions. Use when drafting them.",
                       body=ROUTER_BODY)
    small_corpus.write("evals/triggers/write.jsonl", case_lines(
        {"prompt": "write the commit message", "router": "write", "skill": "commit-message"},
        {"prompt": "commit this staged work", "skill": "commit-message"},
        {"prompt": "draft the pr description", "router": "write", "skill": "pr-description"},
    ) + "not json at all\n")
    small_corpus.write("evals/cases/commit-message-base.toml", 'id = "a"\nprompt = "x"\nskill = "commit-message"\n')
    small_corpus.write("evals/cases/pr-description-base.toml", 'id = "b"\nprompt = "y"\nskill = "pr-description"\n')
    return small_corpus


def cut_proposal(name: str, kind: str = "cut") -> retune.Proposal:
    return retune.Proposal(f"{kind}:{name}", kind, (name,), "Because it is old.", {"days": 400}, True)


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text("utf-8") for p in sorted(root.rglob("*")) if p.is_file()}


def test_apply_refuses_judgment_kinds(small_corpus, capsys):
    before = tree(small_corpus.root)
    proposal = retune.Proposal("merge:review-diff+review-plan", "merge", ("review-diff", "review-plan"),
                               "They overlap.", {}, False)
    assert retune.apply(small_corpus.load(), proposal, yes=True) == 1
    out = capsys.readouterr().out
    assert "needs judgment" in out
    assert "retune --apply cut:" in out
    assert tree(small_corpus.root) == before


@pytest.mark.parametrize("kind", ["differentiate", "rewrite-description", "add-evals"])
def test_apply_explains_every_judgment_kind(small_corpus, capsys, kind):
    proposal = retune.Proposal(f"{kind}:review-diff", kind, ("review-diff",), "r", {}, False)
    assert retune.apply(small_corpus.load(), proposal, yes=True) == 1
    assert "not mechanical" in capsys.readouterr().out


def test_apply_refuses_to_cut_a_router(small_corpus, capsys):
    before = tree(small_corpus.root)
    assert retune.apply(small_corpus.load(), cut_proposal("review"), yes=True) == 1
    assert "router" in capsys.readouterr().err
    assert tree(small_corpus.root) == before


def test_apply_without_yes_or_a_terminal_changes_nothing(cuttable, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    before = tree(cuttable.root)
    assert retune.apply(cuttable.load(), cut_proposal("commit-message")) == 1
    assert tree(cuttable.root) == before
    captured = capsys.readouterr()
    assert "delete skills/atomic/commit-message/" in captured.out
    assert "rerun with --yes" in captured.err


def test_apply_cut_removes_the_skill_and_everything_that_points_at_it(cuttable, capsys):
    cuttable.write("evals/cases/commit-and-pr.toml",
                   'id = "c"\nprompt = "x"\nskill = "pr-description"\ntranscript_must_load = ["commit-message"]\n')
    router_before = (cuttable.root / "skills/routers/write/SKILL.md").read_text("utf-8")
    today = datetime.date(2026, 12, 8)
    assert retune.apply(cuttable.load(), cut_proposal("commit-message"), yes=True, today=today) == 0
    root = cuttable.root
    assert not (root / "skills/atomic/commit-message").exists()
    router = (root / "skills/routers/write/SKILL.md").read_text("utf-8")
    assert "routes: pr-description\n" in router
    assert TICK + "commit-message" + TICK + " |" not in router
    assert TICK + "pr-description" + TICK + " |" in router
    expected = router_before.replace("routes: commit-message, pr-description", "routes: pr-description").replace(
        "| A commit message | " + TICK + "commit-message" + TICK + " |\n", "")
    assert router == expected
    triggers = (root / "evals/triggers/write.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(line)["skill"] for line in triggers[:-1]] == ["pr-description"]
    assert triggers[-1] == "not json at all"
    assert not (root / "evals/cases/commit-message-base.toml").exists()
    assert not (root / "evals/cases/commit-and-pr.toml").exists()
    assert (root / "evals/cases/pr-description-base.toml").exists()
    out = capsys.readouterr().out
    assert "warning: skills/routers/write/SKILL.md:" in out
    assert "still mentions commit-message" in out
    assert "fix these before committing" not in out
    assert skilllib.errors(skilllib.validate(skilllib.load_corpus(root))) == []


def test_cutting_the_last_route_leaves_an_explained_lint_error(small_corpus, capsys):
    corpus = small_corpus.load()
    assert retune.apply(corpus, cut_proposal("review-plan"), yes=True) == 0
    assert retune.apply(small_corpus.load(), cut_proposal("review-diff"), yes=True) == 0
    out = capsys.readouterr().out
    assert "would route to nothing" in out
    assert "routers must list their targets in metadata.routes" in out
    assert "fix these before committing" in out
    problems = skilllib.errors(skilllib.validate(small_corpus.load()))
    assert {p.code for p in problems} == {"routes"}


def test_apply_move_to_niche_yields_a_clean_niche_skill(small_corpus, capsys):
    small_corpus.skill("atomic", "aws-s3", metadata={"tags": "storage"})
    small_corpus.skill("routers", "write", metadata={"routes": "commit-message, pr-description, aws-s3"},
                       description="Write commit messages and pull request descriptions. Use when drafting them.",
                       body=ROUTER_BODY + "| Buckets | " + TICK + "aws-s3" + TICK + " |\n")
    small_corpus.write("evals/triggers/s3.jsonl", case_lines(
        {"prompt": "upload to a bucket", "router": "write", "skill": "aws-s3"},
        {"prompt": "list bucket objects", "skill": "aws-s3"},
    ))
    before = skilllib.errors(skilllib.validate(small_corpus.load()))
    assert [p.code for p in before] == ["niche-leak"]
    assert retune.apply(small_corpus.load(), cut_proposal("aws-s3", "move-to-niche"), yes=True) == 0
    root = small_corpus.root
    assert not (root / "skills/atomic/aws-s3").exists()
    assert (root / "skills/niche/aws-s3/agents/openai.yaml").is_file()
    moved = skilllib.load_corpus(root).get("aws-s3")
    assert moved.tier == "niche"
    assert moved.requires_cli == ["aws"]
    assert moved.origin == "original"
    cases = [json.loads(line) for line in (root / "evals/triggers/s3.jsonl").read_text("utf-8").splitlines()]
    assert cases == [{"prompt": "upload to a bucket", "skill": "aws-s3", "niche": True},
                     {"prompt": "list bucket objects", "skill": "aws-s3", "niche": True}]
    assert "aws-s3" not in (root / "skills/routers/write/SKILL.md").read_text("utf-8")
    assert skilllib.errors(skilllib.validate(skilllib.load_corpus(root))) == []
    assert "fix these before committing" not in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["cut", "move-to-niche"])
def test_apply_keeps_the_adapted_skill_index_current(cuttable, capsys, kind):
    skill_dir = cuttable.skill("atomic", "commit-message", metadata={"origin": "adapted"})
    entry = attribution.render_entry(
        "https://example.org/skill", {"authors": "Example", "license": "CC0-1.0", "retrieved": "2026-12-08"},
        "- Rewrote the commit checklist.",
    )
    (skill_dir / "ATTRIBUTION.md").write_text(attribution.render_file([entry]), encoding="utf-8")
    cuttable.write("ATTRIBUTION.md", f"{attribution.INDEX_START}\n{attribution.INDEX_END}\n")
    attribution.write_index(cuttable.load())

    assert retune.apply(cuttable.load(), cut_proposal("commit-message", kind), yes=True) == 0
    assert "edit ATTRIBUTION.md" in capsys.readouterr().out
    assert attribution.check(cuttable.load()) == []


def test_move_keeps_an_existing_requires_cli(small_corpus):
    small_corpus.skill("atomic", "aws-s3", metadata={"requires-cli": "awscli"})
    small_corpus.skill("routers", "write", metadata={"routes": "commit-message, pr-description, aws-s3"},
                       description="Write commit messages and pull request descriptions. Use when drafting them.",
                       body=ROUTER_BODY + "| Buckets | " + TICK + "aws-s3" + TICK + " |\n")
    assert retune.apply(small_corpus.load(), cut_proposal("aws-s3", "move-to-niche"), yes=True) == 0
    assert small_corpus.load().get("aws-s3").requires_cli == ["awscli"]


def test_apply_appends_to_the_retune_log(cuttable):
    corpus = cuttable.load()
    assert retune.apply(corpus, cut_proposal("commit-message"), yes=True, today=datetime.date(2026, 12, 8)) == 0
    log = (cuttable.root / "retune/LOG.md").read_text("utf-8")
    assert log.startswith("# Retune log\n")
    assert "## 2026-12-08 cut:commit-message\n" in log
    assert "Because it is old." in log
    assert '{"days":400}' in log
    assert "- delete skills/atomic/commit-message/" in log
    assert "- edit skills/routers/write/SKILL.md" in log
    assert "- delete evals/cases/commit-message-base.toml" in log
    second = cut_proposal("pr-description")
    assert retune.apply(cuttable.load(), second, yes=True, today=datetime.date(2026, 12, 9)) == 0
    log = (cuttable.root / "retune/LOG.md").read_text("utf-8")
    assert log.count("# Retune log") == 1
    assert log.index("## 2026-12-08") < log.index("## 2026-12-09 cut:pr-description")


# --------------------------------------------------------------------------
# Command
# --------------------------------------------------------------------------


def run_cli(builder, *argv: str) -> int:
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    retune.register(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(["--root", str(builder.root), "retune", *argv])
    return args.func(args)


def test_cli_json_prints_only_signals_notes_and_proposals(small_corpus, capsys, no_git):
    small_corpus.skill("atomic", "aws-s3")
    assert run_cli(small_corpus, "--json") == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"signals", "notes", "proposals"}
    assert {"move-to-niche:aws-s3"} <= {p["id"] for p in payload["proposals"]}
    assert set(payload["proposals"][0]) == {
        "id", "kind", "targets", "rationale", "evidence", "mechanical", "case_counts", "low_confidence",
    }
    assert payload["signals"]["insufficient_eval_coverage"]["min_cases"] == 20


def test_cli_report_numbers_proposals_and_says_how_to_apply(small_corpus, capsys, no_git):
    small_corpus.skill("atomic", "aws-s3")
    assert run_cli(small_corpus) == 0
    out = capsys.readouterr().out
    assert out.startswith("signals\n")
    assert "notes\n  no usage data" in out
    assert "move-to-niche:aws-s3  [move-to-niche]" in out
    assert "insufficient eval coverage" in out
    assert "low-confidence" in out
    assert "apply with: python3 scripts/skills_cli.py retune --apply move-to-niche:aws-s3" in out
    assert "needs judgment" in out
    assert out.rstrip().splitlines()[-1].endswith("need judgment")


def test_cli_exits_zero_without_proposals(builder, capsys, no_git):
    assert run_cli(builder) == 0
    assert capsys.readouterr().out.rstrip().endswith("0 proposals: 0 mechanical, 0 need judgment")


def test_cli_stale_days_overrides_the_config(small_corpus, capsys, monkeypatch):
    forty_days = datetime.datetime.now(UTC) - datetime.timedelta(days=40)
    monkeypatch.setattr(retune, "git_last_touched", lambda root: lambda skill: forty_days)
    assert run_cli(small_corpus, "--json") == 0
    assert not [p for p in json.loads(capsys.readouterr().out)["proposals"] if p["kind"] == "cut"]
    assert run_cli(small_corpus, "--json", "--stale-days", "30") == 0
    assert [p for p in json.loads(capsys.readouterr().out)["proposals"] if p["kind"] == "cut"]


def test_cli_min_cases_overrides_the_config(small_corpus, capsys, no_git):
    assert run_cli(small_corpus, "--json", "--min-cases", "3") == 0
    coverage = json.loads(capsys.readouterr().out)["signals"]["insufficient_eval_coverage"]
    assert coverage["min_cases"] == 3
    assert coverage["skills"]["review-diff"] == 0


def test_cli_transcripts_report_recorded_outcomes_without_changing_confidence(small_corpus, capsys, no_git):
    fixture_dir = small_corpus.root / "evals/transcripts"
    for name, loaded in (("pass", ["review", "review-plan"]), ("fail", ["review"]), ("missing", None)):
        small_corpus.write(
            f"evals/cases/{name}.toml",
            f'id = "{name}"\nprompt = "review my migration plan"\nharness = "codex"\n'
            'router = "review"\nskill = "review-plan"\ntranscript_must_load = ["review", "review-plan"]\n',
        )
        if loaded is not None:
            small_corpus.write(f"evals/transcripts/{name}.json", json.dumps({
                "harness": "codex",
                "events": [{"type": "skill_load", "skill": skill} for skill in loaded],
            }))
    assert run_cli(small_corpus, "--json") == 0
    original = json.loads(capsys.readouterr().out)
    assert "transcripts" not in original["signals"]
    assert run_cli(small_corpus, "--json", "--transcripts", str(fixture_dir)) == 0
    scored = json.loads(capsys.readouterr().out)
    signal = scored["signals"]["transcripts"]
    assert signal["by_skill"] == {"review-plan": {"pass": 1, "fail": 1, "skip": 1}}
    assert signal["cases"] == {"pass": 1, "fail": 1, "skip": 1}
    assert [(failure["case"], failure["check"]) for failure in signal["failures"]] == [
        ("fail", "transcript:load:review-plan"),
    ]
    assert scored["proposals"] == original["proposals"]


def test_cli_apply_unknown_id_exits_one_and_lists_valid_ids(small_corpus, capsys, no_git):
    small_corpus.skill("atomic", "aws-s3")
    assert run_cli(small_corpus, "--apply", "cut:nonexistent", "--yes") == 1
    assert "valid ids:" in capsys.readouterr().err
    assert run_cli(small_corpus, "--apply", "nonsense") == 1
    assert "move-to-niche:aws-s3" in capsys.readouterr().err


def test_cli_apply_runs_a_listed_proposal(small_corpus, capsys, no_git):
    small_corpus.skill("atomic", "aws-s3")
    small_corpus.skill("routers", "write", metadata={"routes": "commit-message, pr-description, aws-s3"},
                       description="Write commit messages and pull request descriptions. Use when drafting them.",
                       body=ROUTER_BODY + "| Buckets | " + TICK + "aws-s3" + TICK + " |\n")
    assert run_cli(small_corpus, "--apply", "move-to-niche:aws-s3", "--yes") == 0
    assert (small_corpus.root / "skills/niche/aws-s3/SKILL.md").is_file()


def test_cli_apply_accepts_a_hand_typed_cut(small_corpus, capsys, no_git):
    assert run_cli(small_corpus, "--apply", "cut:review-plan", "--yes") == 0
    assert not (small_corpus.root / "skills/atomic/review-plan").exists()
    assert run_cli(small_corpus, "--apply", "cut:review", "--yes") == 1
    assert (small_corpus.root / "skills/routers/review").exists()


def test_cli_apply_of_a_judgment_proposal_exits_one(small_corpus, capsys, no_git):
    small_corpus.write("evals/triggers/a.jsonl", case_lines({"prompt": "p", "skill": "pr-description"}))
    assert run_cli(small_corpus, "--apply", "add-evals:pr-description", "--yes") == 1
    assert "not mechanical" in capsys.readouterr().out
