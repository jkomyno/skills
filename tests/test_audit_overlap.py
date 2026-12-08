"""Tests for the overlap audit."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

import audit_overlap
import skilllib

SHARED_BODY = """# Check a change

Read every hunk of the change before judging it. Note each risky branch, each missing test,
and each place the author assumed an input would be well formed. Report findings in order of
severity and quote the lines they apply to.
"""

UNRELATED = (
    "# Deploy\n\nProvision the staging cluster, roll the release out in waves, watch the error budget, "
    "and roll back when latency climbs.\n"
)


def pair_for(pairs, a: str, b: str):
    return next(p for p in pairs if (p.a, p.b) == tuple(sorted((a, b))))


def make_skill(name: str, description: str, body: str = "Do the work.\n") -> skilllib.Skill:
    return skilllib.Skill(name=name, tier="atomic", path=Path("."), rel=name,
                          frontmatter={"name": name, "description": description}, body=body)


def run_cli(root: Path, *argv: str) -> int:
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    audit_overlap.register(sub)
    args = parser.parse_args(["--root", str(root), "audit", *argv])
    return args.func(args)


def test_tokenize_stems_and_drops_noise():
    assert audit_overlap.tokenize("Reviewing the reviews of review-diff") == ["review", "review", "review", "diff"]
    assert audit_overlap.tokenize("a b x7") == ["x7"]
    assert audit_overlap.tokenize("committing runs added boxes dependencies") == [
        "commit", "run", "add", "box", "dependency"]
    assert audit_overlap.tokenize("status class") == ["status", "class"]


def test_tfidf_vectors_are_unit_length():
    vectors = audit_overlap.tfidf_vectors({"x": "review diff review", "y": "deploy cluster", "z": ""})
    assert sum(w * w for w in vectors["x"].values()) == pytest.approx(1.0)
    assert vectors["z"] == {}


def test_cosine_identical_disjoint_and_empty():
    vectors = audit_overlap.tfidf_vectors({"x": "review the diff", "y": "review the diff", "z": "deploy cluster"})
    assert audit_overlap.cosine(vectors["x"], vectors["y"]) == pytest.approx(1.0)
    assert audit_overlap.cosine(vectors["x"], vectors["z"]) == 0.0
    assert audit_overlap.cosine(vectors["x"], {}) == 0.0


def test_near_identical_bodies_get_merge(builder):
    builder.skill("atomic", "check-change", body=SHARED_BODY, description="Judge a change.")
    builder.skill("atomic", "audit-change", body=SHARED_BODY + "\nAlso list follow-ups.\n",
                  description="Inspect an edit.")
    builder.skill("atomic", "deploy-release", body=UNRELATED, description="Ship a release to staging.")
    corpus = builder.load()
    pairs = audit_overlap.audit(corpus.skills, corpus.config)
    pair = pair_for(pairs, "check-change", "audit-change")
    assert pair.flagged and pair.suggestion == "merge"
    assert pair.body >= corpus.config.get("audit", "body_threshold")
    assert "fold check-change" in pair.reason
    assert not pair_for(pairs, "check-change", "deploy-release").flagged
    assert pairs[0] is pair


def test_similar_descriptions_with_different_bodies_get_differentiate(builder):
    description = "Review pull request diffs for bugs, regressions, and missing tests before merging."
    builder.skill("atomic", "review-alpha", description=description, body=SHARED_BODY)
    builder.skill("atomic", "review-beta", description=description, body=UNRELATED)
    builder.skill("atomic", "write-poem", description="Compose a rhyming poem.", body="# Poem\n\nRhyme the lines.\n")
    corpus = builder.load()
    pair = pair_for(audit_overlap.audit(corpus.skills, corpus.config), "review-alpha", "review-beta")
    assert pair.flagged and pair.suggestion == "differentiate"
    assert pair.body < corpus.config.get("audit", "body_threshold")
    assert "rewrite the descriptions" in pair.reason
    assert "review" in pair.shared_terms


def test_router_and_its_route_are_not_flagged_on_trigger_alone(builder):
    description = "Review pull request diffs for bugs, regressions, and missing tests before merging."
    builder.skill("routers", "review", description=description, metadata={"routes": "review-diff"},
                  body="# Review\n\nLoad \x60review-diff\x60 for code changes.\n")
    builder.skill("atomic", "review-diff", description=description, body=SHARED_BODY)
    builder.skill("atomic", "write-poem", description="Compose a rhyming poem.", body="# Poem\n\nRhyme the lines.\n")
    corpus = builder.load()
    pair = pair_for(audit_overlap.audit(corpus.skills, corpus.config), "review", "review-diff")
    assert pair.trigger >= corpus.config.get("audit", "trigger_threshold")
    assert not pair.flagged and pair.suggestion == "none" and pair.reason == ""


def test_router_repeating_its_route_body_is_flagged(builder):
    builder.skill("routers", "review", description="Pick a review skill.", metadata={"routes": "review-diff"},
                  body=SHARED_BODY + "\nLoad \x60review-diff\x60 for code changes.\n")
    builder.skill("atomic", "review-diff", description="Check a diff.", body=SHARED_BODY)
    builder.skill("atomic", "write-poem", description="Compose a rhyming poem.", body="# Poem\n\nRhyme the lines.\n")
    corpus = builder.load()
    pair = pair_for(audit_overlap.audit(corpus.skills, corpus.config), "review", "review-diff")
    assert pair.flagged and pair.suggestion == "differentiate"
    assert "instead of only routing" in pair.reason


def test_compare_returns_only_pairs_with_the_candidate(small_corpus):
    corpus = small_corpus.load()
    candidate = make_skill("review-patch", "Review a diff or pull request for bugs and missing tests.", SHARED_BODY)
    pairs = audit_overlap.compare(candidate, corpus.skills, corpus.config)
    assert len(pairs) == len(corpus.skills)
    assert all("review-patch" in (p.a, p.b) for p in pairs)
    assert all(p.a < p.b for p in pairs)
    assert pairs == sorted(pairs, key=lambda p: (-max(p.trigger, p.body), p.a, p.b))
    assert (pairs[0].a, pairs[0].b) == ("review-diff", "review-patch")


def test_thresholds_can_be_overridden(builder):
    builder.skill("atomic", "check-change", body=SHARED_BODY, description="Judge a change.")
    builder.skill("atomic", "audit-change", body=SHARED_BODY, description="Inspect an edit.")
    corpus = builder.load()
    pairs = audit_overlap.audit(corpus.skills, corpus.config, body_threshold=1.1, trigger_threshold=1.1)
    assert not any(p.flagged for p in pairs)


def hostile_corpus(builder):
    description = "Review <script>alert(1)</script> diffs for bugs, regressions, and missing tests."
    builder.skill("atomic", "check-change", description=description, body=SHARED_BODY)
    builder.skill("atomic", "audit-change", description=description, body=SHARED_BODY)
    return builder.load()


def test_render_html_escapes_and_has_no_script(builder):
    corpus = hostile_corpus(builder)
    pairs = audit_overlap.audit(corpus.skills, corpus.config)
    document = audit_overlap.render_html(pairs, corpus.skills, corpus.config)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in document
    assert "<script" not in document.lower()
    assert "<details>" in document
    assert "http" not in document.lower()


def test_render_html_says_so_when_nothing_is_flagged(small_corpus):
    corpus = small_corpus.load()
    pairs = audit_overlap.audit(corpus.skills, corpus.config, trigger_threshold=1.1, body_threshold=1.1)
    document = audit_overlap.render_html(pairs, corpus.skills, corpus.config)
    assert "No pairs are flagged" in document


def test_cli_json_is_valid_and_alone_on_stdout(small_corpus, capsys):
    assert run_cli(small_corpus.root, "--json", "--no-html") == 0
    pairs = json.loads(capsys.readouterr().out)
    count = len(small_corpus.load().skills)
    assert len(pairs) == count * (count - 1) // 2
    assert {"a", "b", "trigger", "body", "shared_terms", "flagged", "suggestion", "reason"} <= set(pairs[0])
    assert not (small_corpus.root / "data").exists()


def test_cli_fail_on_flagged_and_report(builder, capsys):
    hostile_corpus(builder)
    assert run_cli(builder.root, "--no-html") == 0
    assert run_cli(builder.root, "--no-html", "--fail-on-flagged") == 1
    out = capsys.readouterr().out
    assert "audit-change <> check-change" in out
    assert "report: skipped" in out
    assert run_cli(builder.root, "--fail-on-flagged", "--trigger-threshold", "1.1", "--body-threshold", "1.1") == 0
    report = builder.root / "data" / "overlap.html"
    assert report.is_file() and "<script" not in report.read_text("utf-8").lower()


def test_cli_all_lists_unflagged_pairs(small_corpus, capsys):
    run_cli(small_corpus.root, "--no-html", "--all")
    out = capsys.readouterr().out
    assert out.count("<>") == 21
    run_cli(small_corpus.root, "--no-html", "--trigger-threshold", "1.1", "--body-threshold", "1.1")
    assert "no overlapping pairs" in capsys.readouterr().out
