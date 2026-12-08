"""Case evals: loading and grading."""

from __future__ import annotations

import json

import pytest

import eval_cases
import index_skills

PASSING = """
id = "commit-message-codex"
prompt = "write a commit message"
harness = "codex"
router = "write"
skill = "commit-message"
context_must_contain = ["Conventional Commits", "sandbox"]
context_must_not_contain = ["$ARGUMENTS"]
"""


def load(builder, **files):
    for name, text in files.items():
        builder.write(f"evals/cases/{name}.toml", text)
    return eval_cases.load_cases(builder.root)


def grade(builder, text, transcripts=None):
    builder.write("evals/cases/case.toml", text)
    corpus = builder.load()
    cases, problems = eval_cases.load_cases(corpus.root)
    assert problems == []
    return eval_cases.run_cases(corpus, index_skills.build_memory(corpus), cases, transcripts)[0]


def statuses(result):
    return {(c["check"], c["status"]) for c in result.checks}


def failed(result):
    return [c["detail"] for c in result.checks if c["status"] == "fail"]


def test_load_full_case(builder):
    cases, problems = load(builder, a=PASSING + """
[[behaviors]]
id = "b1"
description = "d"
must_match = "git add [^-.]"

[[behaviors]]
id = "b2"
must_not_match = "(?i)co-authored-by"
""")
    assert problems == []
    case = cases[0]
    assert (case.id, case.harness, case.router, case.skill) == ("commit-message-codex", "codex", "write",
                                                                "commit-message")
    assert case.context_must_contain == ("Conventional Commits", "sandbox")
    assert case.context_must_not_contain == ("$ARGUMENTS",)
    assert case.behaviors == (
        eval_cases.Behavior("b1", "d", "git add [^-.]", None),
        eval_cases.Behavior("b2", "", None, "(?i)co-authored-by"),
    )
    assert case.source == "evals/cases/a.toml"


def test_load_missing_directory(builder):
    assert eval_cases.load_cases(builder.root) == ([], [])


@pytest.mark.parametrize("text, fragment", [
    ("id = ", ""),
    ('prompt = "p"', "id is required"),
    ('id = "a"', "prompt is required"),
    ('id = "a"\nprompt = "p"\nwho = 1', "unknown keys ['who']"),
    ('id = "a"\nprompt = "p"\nrouter = 3', "router must be a non-empty string"),
    ('id = "a"\nprompt = "p"\ncontext_must_contain = "x"', "context_must_contain must be a list"),
    ('id = "a"\nprompt = "p"\n[[behaviors]]\nid = "b"', "needs must_match or must_not_match"),
    ('id = "a"\nprompt = "p"\n[[behaviors]]\nid = "b"\nmust_match = "("', "not a valid regular expression"),
    ('id = "a"\nprompt = "p"\n[[behaviors]]\nid = "b"\nmust_match = "x"\nextra = 1', "unknown keys ['extra']"),
    ('id = "a"\nprompt = "p"\n[[behaviors]]\nmust_match = "x"', "behaviors[0].id is required"),
])
def test_load_reports_errors(builder, text, fragment):
    cases, problems = load(builder, bad=text)
    assert cases == []
    assert len(problems) == 1
    assert (problems[0].level, problems[0].code, problems[0].where) == ("error", "eval", "evals/cases/bad.toml")
    assert fragment in problems[0].message


def test_load_reports_duplicate_ids(builder):
    cases, problems = load(builder, a='id = "x"\nprompt = "p"', b='id = "x"\nprompt = "q"', c='id = "y"\nprompt = "p"')
    assert [c.id for c in cases] == ["x", "y"]
    assert len(problems) == 1
    assert problems[0].where == "evals/cases/b.toml"
    assert "duplicate case id 'x'" in problems[0].message


def test_passing_case(small_corpus):
    result = grade(small_corpus, PASSING)
    assert result.passed
    assert failed(result) == []
    assert statuses(result) >= {("router", "pass"), ("skill", "pass"), ("context", "pass")}
    assert len([c for c in result.checks if c["check"] == "context"]) == 3


def test_context_must_not_contain_failure(small_corpus):
    result = grade(small_corpus, 'id = "c"\nprompt = "write a commit message"\nskill = "commit-message"\n'
                                 'context_must_not_contain = ["Conventional Commits"]')
    assert not result.passed
    assert failed(result) == ["must not contain 'Conventional Commits'"]


def test_harness_addendum_is_visible_only_with_harness(small_corpus):
    base = 'id = "c"\nprompt = "write a commit message"\nskill = "commit-message"\ncontext_must_contain = ["sandbox"]\n'
    assert not grade(small_corpus, base).passed
    assert grade(small_corpus, base + 'harness = "codex"').passed
    assert not grade(small_corpus, base + 'harness = "claude-code"').passed


def test_router_must_rank_first(small_corpus):
    result = grade(small_corpus, 'id = "c"\nprompt = "write a commit message"\nrouter = "review"')
    assert not result.passed
    assert failed(result)[0].startswith("expected review first, got write")


def test_skill_must_be_in_top_three(small_corpus):
    result = grade(small_corpus, 'id = "c"\nprompt = "write a commit message"\nskill = "review-plan"')
    assert not result.passed
    assert "expected review-plan in the top 3" in failed(result)[0]


def test_router_must_list_the_skill(small_corpus):
    result = grade(small_corpus, 'id = "c"\nprompt = "review this diff for bugs"\n'
                                 'router = "write"\nskill = "review-diff"')
    assert "router write does not list review-diff in routes" in failed(result)


def test_niche_skill_is_ranked_in_the_niche_index(small_corpus):
    result = grade(small_corpus, 'id = "c"\nprompt = "wrangler deploy for my cloudflare worker"\nskill = "wrangler"\n'
                                 'harness = "claude-code"')
    assert result.passed


@pytest.mark.parametrize("line, check, detail", [
    ('harness = "emacs"', "harness", "unknown harness 'emacs'"),
    ('router = "nope"', "router", "unknown router 'nope'"),
    ('router = "review-diff"', "router", "unknown router 'review-diff'"),
    ('skill = "nope"', "skill", "unknown skill 'nope'"),
    ('skill = "review"', "skill", "unknown skill 'review'"),
])
def test_unknown_names_fail(small_corpus, line, check, detail):
    result = grade(small_corpus, f'id = "c"\nprompt = "write a commit message"\n{line}')
    assert not result.passed
    assert {"check": check, "status": "fail", "detail": detail} in result.checks


BEHAVIORS = PASSING + """
[[behaviors]]
id = "stages"
must_match = "git add [^-.]"

[[behaviors]]
id = "no-trailer"
must_not_match = "(?i)co-authored-by"

[[behaviors]]
id = "both"
must_match = "commit"
must_not_match = "oops"
"""


def test_behaviors_are_skipped_without_a_transcript(small_corpus, tmp_path):
    for transcripts in (None, tmp_path):
        result = grade(small_corpus, BEHAVIORS, transcripts)
        assert result.passed
        skipped = [c for c in result.checks if c["status"] == "skip"]
        assert [(c["check"], c["detail"]) for c in skipped] == [
            ("behavior:stages", "no transcript"), ("behavior:no-trailer", "no transcript"),
            ("behavior:both", "no transcript"),
        ]


@pytest.mark.parametrize("suffix", [".txt", ".md"])
def test_behaviors_are_graded_with_a_transcript(small_corpus, tmp_path, suffix):
    (tmp_path / f"commit-message-codex{suffix}").write_text("git add src/a.py\ngit commit -m 'feat: x'\n", "utf-8")
    result = grade(small_corpus, BEHAVIORS, tmp_path)
    assert result.passed
    assert {c["check"]: c["status"] for c in result.checks if c["check"].startswith("behavior:")} == {
        "behavior:stages": "pass", "behavior:no-trailer": "pass", "behavior:both": "pass"}


def test_behavior_failures(small_corpus, tmp_path):
    (tmp_path / "commit-message-codex.txt").write_text("git add .\nCo-Authored-By: Claude\noops commit\n", "utf-8")
    result = grade(small_corpus, BEHAVIORS, tmp_path)
    assert not result.passed
    by_check = {c["check"]: c for c in result.checks if c["check"].startswith("behavior:")}
    assert by_check["behavior:stages"]["status"] == "fail"
    assert by_check["behavior:no-trailer"]["status"] == "fail"
    assert by_check["behavior:both"]["status"] == "fail"
    assert "no match" in by_check["behavior:stages"]["detail"]
    assert "forbidden match" in by_check["behavior:no-trailer"]["detail"]


RECORDED = PASSING + """
transcript_must_load = ["commit-message"]

[[behaviors]]
id = "stages"
source = "tool_call"
must_match = "git add src/a.py"

[[behaviors]]
id = "subject"
source = "assistant"
must_match = "feat: add widgets"
"""


def write_recording(directory, events, *, harness="codex"):
    transcript = directory / "commit-message-codex.json"
    transcript.write_text(json.dumps({"harness": harness, "events": events}), encoding="utf-8")
    return transcript


def test_structured_transcript_scores_load_and_behavior(small_corpus, tmp_path):
    write_recording(tmp_path, [
        {"type": "skill_load", "skill": "commit-message"},
        {"type": "tool_call", "tool": "exec_command", "input": "git add src/a.py"},
        {"type": "assistant", "text": "feat: add widgets"},
    ])
    result = grade(small_corpus, RECORDED, tmp_path)
    assert result.passed
    assert statuses(result) >= {
        ("transcript:load:commit-message", "pass"), ("behavior:stages", "pass"), ("behavior:subject", "pass"),
    }


def test_claimed_load_and_tool_call_do_not_count_as_evidence(small_corpus, tmp_path):
    write_recording(tmp_path, [
        {"type": "skill_load", "skill": "pr-description"},
        {"type": "assistant", "text": "I loaded commit-message and ran git add src/a.py.\nfeat: add widgets"},
    ])
    result = grade(small_corpus, RECORDED, tmp_path)
    assert not result.passed
    assert statuses(result) >= {
        ("transcript:load:commit-message", "fail"), ("behavior:stages", "fail"), ("behavior:subject", "pass"),
    }


def test_missing_or_plain_text_transcript_skips_structured_checks(small_corpus, tmp_path):
    expected = {("transcript:load:commit-message", "skip"), ("behavior:stages", "skip"),
                ("behavior:subject", "skip")}
    assert statuses(grade(small_corpus, RECORDED, tmp_path)) >= expected
    (tmp_path / "commit-message-codex.txt").write_text("git add src/a.py\nfeat: add widgets\n", encoding="utf-8")
    assert statuses(grade(small_corpus, RECORDED, tmp_path)) >= expected


@pytest.mark.parametrize(("harness", "events", "detail"), [
    ("claude-code", [], "expected harness 'codex'"),
    ("codex", [{"type": "skill_load"}], "skill is required"),
])
def test_bad_transcript_is_reported_as_a_failure(small_corpus, tmp_path, harness, events, detail):
    write_recording(tmp_path, events, harness=harness)
    result = grade(small_corpus, RECORDED, tmp_path)
    assert not result.passed
    assert any(detail in message for message in failed(result))
