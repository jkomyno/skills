"""Trigger evals: loading, scoring, bars, and the eval command."""

from __future__ import annotations

import argparse
import json

import pytest

import eval_triggers
import index_skills
import route
import skilllib

PERFECT = [
    {"prompt": "review my pull request", "router": "review", "skill": "review-diff"},
    {"prompt": "review this diff for bugs and regressions", "skill": "review-diff"},
    {"prompt": "review the implementation plan for gaps and risks", "router": "review", "skill": "review-plan"},
    {"prompt": "check the plan for unstated assumptions", "skill": "review-plan"},
    {"prompt": "write a commit message", "router": "write", "skill": "commit-message"},
    {"prompt": "write a conventional commits message for the staged changes", "skill": "commit-message"},
    {"prompt": "draft a pull request description with test evidence", "router": "write",
     "skill": "pr-description"},
    {"prompt": "summary and motivation for the pull request description", "skill": "pr-description"},
    {"prompt": "wrangler deploy fails for my cloudflare worker", "skill": "wrangler", "niche": True},
    {"prompt": "debug a cloudflare workers deploy", "skill": "wrangler", "niche": True},
]


def write_triggers(builder, rows, name="main.jsonl"):
    builder.write(f"evals/triggers/{name}", "\n".join(json.dumps(row) for row in rows) + "\n")


def evaluate(builder, rows):
    write_triggers(builder, rows)
    corpus = builder.load()
    conn = index_skills.build_memory(corpus)
    cases, problems = eval_triggers.load_trigger_cases(corpus.root)
    return eval_triggers.run_triggers(corpus, conn, cases, problems)


def test_load_good_lines_and_blank_lines(builder):
    builder.write("evals/triggers/b.jsonl", '{"prompt": "second", "skill": "x", "niche": true}\n')
    builder.write("evals/triggers/a.jsonl",
                  '{"prompt": "first", "router": "r"}\n\n   \n{"prompt": "third", "skill": "y"}\n')
    cases, problems = eval_triggers.load_trigger_cases(builder.root)
    assert problems == []
    assert [c.prompt for c in cases] == ["first", "third", "second"]
    assert cases[0] == eval_triggers.TriggerCase("first", "r", None, False, "evals/triggers/a.jsonl:1")
    assert cases[1].source == "evals/triggers/a.jsonl:4"
    assert cases[2].niche is True


def test_load_missing_directory(builder):
    assert eval_triggers.load_trigger_cases(builder.root) == ([], [])


@pytest.mark.parametrize("line, fragment", [
    ("{not json", "malformed JSON"),
    ('["a"]', "JSON object"),
    ('{"prompt": "p", "skill": "s", "extra": 1}', "unknown keys"),
    ('{"router": "r"}', "prompt is required"),
    ('{"prompt": "p"}', "needs a router, a skill"),
    ('{"prompt": "p", "skill": "s", "niche": "yes"}', "niche must be"),
])
def test_load_rejects_bad_lines(builder, line, fragment):
    builder.write("evals/triggers/bad.jsonl", line + "\n" + '{"prompt": "ok", "skill": "s"}\n')
    cases, problems = eval_triggers.load_trigger_cases(builder.root)
    assert [c.prompt for c in cases] == ["ok"]
    assert len(problems) == 1
    assert (problems[0].level, problems[0].code, problems[0].where) == ("error", "eval", "evals/triggers/bad.jsonl:1")
    assert fragment in problems[0].message


def test_perfect_run_passes(small_corpus):
    report = evaluate(small_corpus, PERFECT)
    assert report.problems == []
    assert report.passed
    assert report.failures == []
    assert report.cases == len(PERFECT)
    assert (report.router_cases, report.skill_cases) == (4, 10)
    assert report.router_hit1 == report.skill_hit1 == report.skill_hit3 == 1.0
    assert set(report.per_skill) == {s.name for s in small_corpus.load().skills}
    assert report.per_skill["review"] == {"tier": "routers", "cases": 2, "hit1": 1.0, "hit3": None}
    assert report.per_skill["wrangler"] == {"tier": "niche", "cases": 2, "hit1": 1.0, "hit3": 1.0}


def test_wrong_expectation_is_a_failure_and_breaks_the_bar(small_corpus):
    rows = [dict(row) for row in PERFECT]
    for index, wrong in ((0, "review-plan"), (1, "review-plan"), (4, "pr-description"), (5, "pr-description")):
        rows[index]["skill"] = wrong
    report = evaluate(small_corpus, rows)
    assert not report.passed
    assert [f["kind"] for f in report.failures] == ["skill"] * 4
    miss = report.failures[0]
    assert miss["source"] == "evals/triggers/main.jsonl:1"
    assert miss["prompt"] == "review my pull request"
    assert miss["expected"] == "review-plan"
    assert miss["got"][0] == "review-diff" and len(miss["got"]) <= 3
    assert report.skill_hit1 == pytest.approx(0.6)
    assert any("skill Hit@1" in p and "below the bar" in p for p in report.problems)
    assert report.per_skill["review-plan"]["hit1"] < 1.0


def test_router_miss_is_reported(small_corpus):
    rows = [{"prompt": "write a commit message", "router": "review"}, *PERFECT]
    report = evaluate(small_corpus, rows)
    assert report.failures[0]["kind"] == "router"
    assert report.failures[0]["expected"] == "review"
    assert report.failures[0]["got"][0] == "write"
    assert any("router Hit@1" in p for p in report.problems)


def test_coverage_problem_for_thin_skills(small_corpus):
    report = evaluate(small_corpus, PERFECT[:-1])
    assert not report.passed
    assert report.problems == ["wrangler has 1 case(s); every skill needs at least 2"]
    assert report.per_skill["wrangler"]["cases"] == 1


def test_skill_without_cases_has_empty_rates(small_corpus):
    report = evaluate(small_corpus, PERFECT[:8])
    assert report.per_skill["wrangler"] == {"tier": "niche", "cases": 0, "hit1": None, "hit3": None}
    assert report.skill_cases == 8


def test_routed_problem(small_corpus):
    rows = [*PERFECT, {"prompt": "review my pull request", "router": "write", "skill": "review-diff"}]
    report = evaluate(small_corpus, rows)
    assert any("routed" in p and "'write'" in p and "'review-diff'" in p for p in report.problems)
    assert not report.passed


def test_niche_case_and_unknown_names(small_corpus):
    rows = [
        {"prompt": "wrangler deploy", "skill": "nope"},
        {"prompt": "wrangler deploy", "router": "review-diff"},
        {"prompt": "wrangler deploy", "skill": "wrangler"},
        {"prompt": "review this diff", "skill": "review-diff", "niche": True},
        {"prompt": "review this diff", "skill": "review"},
    ]
    report = evaluate(small_corpus, [*PERFECT, *rows])
    text = "\n".join(report.problems)
    assert "skill 'nope' does not exist" in text
    assert "router 'review-diff' is not a router" in text
    assert "skill 'wrangler' is in niche/, but this case expects atomic/; set niche=true" in text
    assert "skill 'review-diff' is in atomic/, but this case expects niche/" in text
    assert "skill 'review' is in routers/" in text
    assert report.cases == len(PERFECT) + 5
    assert report.skill_cases == 10
    assert not report.passed


def test_niche_leak_into_general_index_is_a_problem(small_corpus, monkeypatch):
    corpus = small_corpus.load()
    conn = index_skills.build_memory(corpus)
    real = route.route

    def leaky(conn, query, **kwargs):
        hits = real(conn, query, **kwargs)
        if kwargs.get("k") == eval_triggers.LEAK_DEPTH:
            hits.append(real(conn, query, k=1, niche=True)[0])
        return hits

    monkeypatch.setattr(route, "route", leaky)
    case = eval_triggers.TriggerCase("wrangler deploy for cloudflare", None, "wrangler", True, "x:1")
    report = eval_triggers.run_triggers(corpus, conn, [case])
    assert "x:1: niche skill 'wrangler' leaks into the general index" in report.problems


def test_load_problems_fail_the_run(small_corpus):
    problem = skilllib.Problem("error", "eval", "evals/triggers/x.jsonl:3", "malformed JSON: boom")
    corpus = small_corpus.load()
    conn = index_skills.build_memory(corpus)
    cases = [eval_triggers.TriggerCase(row["prompt"], row.get("router"), row.get("skill"), row.get("niche", False),
                                       f"t:{i}") for i, row in enumerate(PERFECT)]
    report = eval_triggers.run_triggers(corpus, conn, cases, [problem])
    assert report.problems == [str(problem)]
    assert not report.passed


def test_empty_corpus_with_no_cases_passes(builder):
    corpus = builder.load()
    report = eval_triggers.run_triggers(corpus, index_skills.build_memory(corpus), [])
    assert report.passed
    assert report.per_skill == {}
    assert report.router_hit1 is None and report.skill_hit1 is None and report.skill_hit3 is None


# --------------------------------------------------------------------------
# Command
# --------------------------------------------------------------------------


def run_command(root, *argv):
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    eval_triggers.register(sub)
    args = parser.parse_args(["--root", str(root), "eval", *argv])
    return args.func(args)


def test_cli_json_passes(small_corpus, capsys):
    write_triggers(small_corpus, PERFECT)
    assert run_command(small_corpus.root, "--json") == 0
    out = capsys.readouterr()
    payload = json.loads(out.out)
    assert payload["passed"] is True
    assert payload["fingerprint"] == skilllib.fingerprint(small_corpus.root)
    assert payload["triggers"]["router_hit1"] == 1.0
    assert payload["cases"] == []
    assert out.err == ""


def test_cli_json_fails_on_a_miss(small_corpus, capsys):
    write_triggers(small_corpus, [*PERFECT, {"prompt": "write a commit message", "router": "review"}])
    assert run_command(small_corpus.root, "--json") == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is False
    assert payload["triggers"]["passed"] is False
    assert payload["triggers"]["failures"][0]["expected"] == "review"


def test_cli_case_load_errors_fail_the_run(small_corpus, capsys):
    write_triggers(small_corpus, PERFECT)
    small_corpus.write("evals/cases/broken.toml", "id = \n")
    assert run_command(small_corpus.root, "--json") == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["cases"][0]["id"] == "evals/cases/broken.toml"
    assert payload["cases"][0]["checks"][0]["check"] == "load"
    assert run_command(small_corpus.root, "--json", "--triggers-only") == 0


def test_cli_transcripts_are_opt_in_and_failed_checks_fail_the_run(small_corpus, capsys):
    write_triggers(small_corpus, PERFECT)
    small_corpus.write("evals/cases/commit.toml", 'id = "commit"\nprompt = "write a commit message"\n'
                       'harness = "codex"\nskill = "commit-message"\ntranscript_must_load = ["commit-message"]\n')
    fixture = small_corpus.write("evals/transcripts/commit.json", '{"harness": "codex", "events": []}\n')

    assert run_command(small_corpus.root, "--json") == 0
    assert "transcripts" not in json.loads(capsys.readouterr().out)

    assert run_command(small_corpus.root, "--json", "--transcripts", str(fixture.parent)) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["triggers"]["passed"] is True
    assert report["transcripts"] == {"pass": 0, "fail": 1, "skip": 0}
    assert report["passed"] is False


def test_cli_human_output(small_corpus, capsys):
    write_triggers(small_corpus, [*PERFECT, {"prompt": "write a commit message", "router": "review"}])
    small_corpus.write("evals/cases/ok.toml", 'id = "ok"\nprompt = "review my pull request"\nrouter = "review"\n')
    assert run_command(small_corpus.root) == 1
    out = capsys.readouterr().out
    assert "router Hit@1" in out and "bar 90%" in out
    assert "misses (1)" in out and "expected review (router), got write" in out
    assert "PASS  ok" in out
    assert "problems" in out
    assert out.rstrip().endswith("FAIL")


def test_cli_passing_run_prints_pass(small_corpus, capsys):
    write_triggers(small_corpus, PERFECT)
    assert run_command(small_corpus.root, "--triggers-only") == 0
    out = capsys.readouterr().out
    assert out.rstrip().endswith("PASS")
    assert "case evals" not in out


def test_cli_save_writes_a_run_file(small_corpus, capsys):
    write_triggers(small_corpus, PERFECT)
    assert run_command(small_corpus.root, "--json", "--save") == 0
    out = capsys.readouterr()
    saved = list((small_corpus.root / "data" / "runs").glob("*.json"))
    assert len(saved) == 1
    assert out.err.strip() == str(saved[0])
    assert json.loads(saved[0].read_text("utf-8")) == json.loads(out.out)


def test_cli_verbose_lists_every_skill(small_corpus, capsys):
    write_triggers(small_corpus, PERFECT)
    run_command(small_corpus.root, "--triggers-only")
    quiet = capsys.readouterr().out
    run_command(small_corpus.root, "--triggers-only", "--verbose")
    verbose = capsys.readouterr().out
    assert "review-plan" not in quiet
    assert "review-plan" in verbose


def test_cli_modes_are_exclusive(small_corpus):
    with pytest.raises(SystemExit):
        run_command(small_corpus.root, "--triggers-only", "--cases-only")

