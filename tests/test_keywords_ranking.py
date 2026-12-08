"""metadata.keywords and coverage-first ranking."""

from __future__ import annotations

import index_skills
import route
import skilllib
import terms


def codes(builder, code):
    return [p for p in skilllib.validate(builder.load()) if p.code == code]


def test_keywords_are_parsed_from_metadata(builder):
    builder.skill("routers", "fix", metadata={"routes": "debug"})
    builder.skill("atomic", "debug", metadata={"keywords": "intermittent, root cause"})
    assert builder.load().get("debug").keywords == ["intermittent", "root cause"]


def test_too_many_keywords_is_an_error(builder):
    builder.skill("routers", "fix", metadata={"routes": "debug"})
    builder.skill("atomic", "debug", metadata={"keywords": ", ".join(f"word{i}" for i in range(13))})
    found = codes(builder, "keywords")
    assert [p.level for p in found] == ["error"] and "limit of 12" in found[0].message


def test_keyword_repeating_the_description_is_a_warning(builder):
    builder.skill("routers", "fix", metadata={"routes": "debug"})
    builder.skill("atomic", "debug", description="Find the cause of a failing test. Use when a test is flaky.",
                  metadata={"keywords": "flaky, intermittent"})
    found = codes(builder, "keywords")
    assert [p.level for p in found] == ["warning"] and "'flaky'" in found[0].message


def test_keywords_reach_a_skill_the_description_does_not(small_corpus):
    small_corpus.skill("atomic", "review-diff", metadata={"tags": "review, diff", "keywords": "LGTM, changeset"},
                       description="Review a diff or pull request for bugs, regressions, and missing tests.",
                       body="# Review a diff\n\nRead every hunk.\n")
    conn = index_skills.build_memory(small_corpus.load())
    hits = route.route(conn, "does this changeset look ok", tier="atomic")
    assert hits[0].name == "review-diff" and hits[0].coverage == 1


def test_keywords_are_not_part_of_the_surface_a_model_sees(small_corpus):
    small_corpus.skill("routers", "review", metadata={"routes": "review-diff, review-plan", "keywords": "changeset"},
                       description="Review code, diffs, pull requests, and plans. Use when asked to review work.")
    conn = index_skills.build_memory(small_corpus.load())
    assert route.route(conn, "changeset", routers_only=True, surface_only=True) == []
    assert [h.name for h in route.route(conn, "changeset", routers_only=True)] == ["review"]


def test_coverage_outranks_incidental_body_matches(builder):
    builder.skill("routers", "work", metadata={"routes": "commit-message, import-notes"})
    builder.skill("atomic", "commit-message", description="Write the commit message for staged changes.",
                  body="# Commit\n\nSummarise the change.\n")
    builder.skill("atomic", "import-notes", description="Import release notes from another project into the docs.",
                  body="# Import\n\n" + "The staged copy is staged, then the staged files are staged again.\n" * 6)
    conn = index_skills.build_memory(builder.load())
    hits = route.route(conn, "staged. write the commit", tier="atomic")
    assert [h.name for h in hits][:1] == ["commit-message"]
    assert hits[0].coverage > hits[1].coverage


def test_name_match_breaks_a_coverage_tie(builder):
    builder.skill("routers", "alpha", description="Choose the skill for handling tasks in general, every day.",
                  metadata={"routes": "one"})
    builder.skill("routers", "skill-corpus", description="Choose the right tool for maintaining this repository.",
                  metadata={"routes": "one"})
    builder.skill("atomic", "one")
    conn = index_skills.build_memory(builder.load())
    hits = route.route(conn, "what about my skills", routers_only=True, surface_only=True)
    assert [h.name for h in hits] == ["skill-corpus", "alpha"]


def test_tokenize_drops_stopwords_and_stems():
    assert terms.tokenize("Reviewing the staged commits, please") == ["review", "stag", "commit"]
