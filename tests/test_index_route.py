"""The FTS5 index, the router, and the index and lint commands."""

from __future__ import annotations

import sqlite3

import pytest

import index_skills
import route
import skilllib


@pytest.fixture
def corpus(small_corpus):
    return small_corpus.load()


@pytest.fixture
def conn(corpus):
    connection = index_skills.build_memory(corpus)
    yield connection
    connection.close()


def names(hits) -> list[str]:
    return [h.name for h in hits]


def cli(root, *argv: str) -> int:
    return skilllib.run_standalone(index_skills.register, ["--root", str(root), *argv], default="index")


# --- building --------------------------------------------------------------


def test_build_counts(corpus):
    counts = index_skills.build(sqlite3.connect(":memory:"), corpus)
    assert counts == {"skills": 7, "routers": 2, "atomic": 4, "niche": 1, "views": 8}


def test_tables_hold_one_row_per_skill(conn):
    assert conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0] == 7
    assert conn.execute("SELECT COUNT(*) FROM general_fts").fetchone()[0] == 6
    assert conn.execute("SELECT COUNT(*) FROM niche_fts").fetchone()[0] == 1


def test_only_skills_with_addenda_get_a_harness_view(conn):
    rows = conn.execute("SELECT name, harness FROM views WHERE harness != 'base' ORDER BY name").fetchall()
    assert rows == [("commit-message", "codex")]


def test_index_records_every_configured_harness(conn):
    assert index_skills.indexed_harnesses(conn) == ["agy", "claude-code", "codex", "opencode", "pi"]


def test_duplicate_names_index_the_first_skill_only(small_corpus):
    small_corpus.skill("niche", "review-diff")
    conn = index_skills.build_memory(small_corpus.load())
    assert conn.execute("SELECT COUNT(*) FROM skills WHERE name = 'review-diff'").fetchone()[0] == 1


def test_notes_column_rejects_unsafe_harness_ids():
    assert index_skills.notes_column("codex") == "notes_codex"
    assert index_skills.notes_column("claude-code") == "notes_claude_code"
    for unsafe in ("bad id", "x; DROP TABLE skills", "Codex", "a_b", "-a"):
        with pytest.raises(ValueError, match="lowercase"):
            index_skills.notes_column(unsafe)


# --- the niche boundary ----------------------------------------------------

NICHE_QUERIES = ["wrangler", "cloudflare workers deploy", "wrangler deploy config", "review the diff of the config"]


@pytest.mark.parametrize("query", NICHE_QUERIES)
def test_niche_skills_never_appear_in_the_general_index(conn, query):
    for kwargs in ({}, {"tier": "niche"}, {"surface_only": True}, {"harness": "codex"}, {"k": 50}):
        assert "wrangler" not in names(route.route(conn, query, **kwargs))


def test_niche_skills_are_returned_with_niche_true(conn):
    hits = route.route(conn, "deploy a cloudflare worker with wrangler", niche=True)
    assert names(hits) == ["wrangler"]
    assert hits[0].tier == "niche"


def test_niche_search_never_returns_general_skills(conn):
    assert names(route.route(conn, "review diff commit", niche=True)) == ["wrangler"]


# --- filters ---------------------------------------------------------------


def test_routers_only(conn):
    hits = route.route(conn, "review diff pull request commit", routers_only=True)
    assert hits
    assert {h.tier for h in hits} == {"routers"}


def test_tier_filter(conn):
    hits = route.route(conn, "review diff pull request commit", tier="atomic", k=10)
    assert hits
    assert {h.tier for h in hits} == {"atomic"}


def test_without_filters_all_general_tiers_appear(conn):
    assert {h.tier for h in route.route(conn, "review diff pull request", k=10)} == {"routers", "atomic"}


def test_top_hit_for_a_clear_prompt(conn):
    assert route.route(conn, "review this diff for regressions")[0].name == "review-diff"
    assert route.route(conn, "write a conventional commit message")[0].name == "commit-message"


def test_surface_only_ignores_terms_found_only_in_the_body(conn):
    assert names(route.route(conn, "hunk")) == ["review-diff"]
    assert route.route(conn, "hunk", surface_only=True) == []


def test_surface_only_still_matches_name_and_description(conn):
    assert names(route.route(conn, "regressions", surface_only=True)) == ["review-diff"]


def test_k_limits_the_result_count(conn):
    assert len(route.route(conn, "review diff plan commit pull request", k=2)) == 2
    assert len(route.route(conn, "review diff plan commit pull request", k=1)) == 1


def test_non_positive_k_returns_nothing(conn):
    assert route.route(conn, "review", k=0) == []
    assert route.route(conn, "review", k=-1) == []


def test_scores_are_positive_and_descending(conn):
    hits = route.route(conn, "review diff plan", k=10)
    scores = [h.score for h in hits]
    assert all(score > 0 for score in scores)
    assert scores == sorted(scores, reverse=True)


# --- harness views ---------------------------------------------------------


def test_term_only_in_a_harness_addendum_needs_that_harness(conn):
    assert route.route(conn, "sandbox") == []
    hits = route.route(conn, "sandbox", harness="codex")
    assert names(hits) == ["commit-message"]
    assert hits[0].view == "codex"


def test_other_harnesses_do_not_see_the_codex_addendum(conn):
    assert route.route(conn, "sandbox", harness="claude-code") == []


def test_view_is_base_when_the_harness_has_no_addendum_for_the_skill(conn):
    hits = route.route(conn, "review diff", harness="codex")
    assert hits
    assert {h.view for h in hits} == {"base"}


def test_view_is_base_without_a_harness(conn):
    assert {h.view for h in route.route(conn, "commit message")} == {"base"}


def test_surface_only_ignores_harness_addenda(conn):
    assert route.route(conn, "sandbox", harness="codex", surface_only=True) == []


def test_unknown_harness_raises(conn):
    with pytest.raises(ValueError, match="unknown harness 'nonesuch'"):
        route.route(conn, "review", harness="nonesuch")


# --- hits ------------------------------------------------------------------


def test_hit_routers_lists_the_routing_router(conn):
    hits = {h.name: h for h in route.route(conn, "review diff commit message pr description", k=10)}
    assert hits["review-diff"].routers == ("review",)
    assert hits["commit-message"].routers == ("write",)
    assert hits["review"].routers == ()


def test_hit_routers_lists_every_router_that_routes_to_a_skill(small_corpus):
    small_corpus.skill("routers", "extra", metadata={"routes": "review-diff"})
    conn = index_skills.build_memory(small_corpus.load())
    hit = next(h for h in route.route(conn, "review diff", k=10) if h.name == "review-diff")
    assert hit.routers == ("extra", "review")


def test_hit_carries_description_and_path(conn):
    hit = route.route(conn, "review diff")[0]
    assert hit.path.startswith("skills/")
    assert hit.description


def test_format_hits(conn):
    text = route.format_hits(route.route(conn, "review diff"))
    assert "review-diff" in text
    assert "(via review)" in text
    assert route.format_hits([]) == "no matching skill"


# --- query handling --------------------------------------------------------

HOSTILE_QUERIES = [
    '"',
    "*",
    "(",
    ")",
    "AND",
    "NEAR",
    "OR NOT",
    'review "diff',
    "diff* AND (review",
    "NEAR(diff review, 3)",
    "name: review",
    "{name}: diff",
    "-diff ^review",
    "review' OR 1=1 --",
]


@pytest.mark.parametrize("query", HOSTILE_QUERIES)
def test_fts_syntax_in_a_query_never_raises(conn, query):
    assert isinstance(route.route(conn, query), list)
    assert isinstance(route.route(conn, query, harness="codex", niche=True), list)


def test_quoted_words_inside_hostile_input_still_match(conn):
    assert route.route(conn, 'review "diff')[0].name == "review-diff"


@pytest.mark.parametrize("query", ["", "   ", "!!!", "the of and"])
def test_empty_and_stopword_queries_do_not_raise(conn, query):
    assert isinstance(route.route(conn, query), list)


@pytest.mark.parametrize("query", ["", "   ", "!!!"])
def test_queries_without_words_return_nothing(conn, query):
    assert route.route(conn, query) == []


def test_query_terms_drop_stopwords_and_duplicates():
    assert route.query_terms("Please review the diff, the DIFF!") == ["review", "diff"]


def test_query_terms_fall_back_to_stopwords_when_nothing_else_is_left():
    assert route.query_terms("the of") == ["the", "of"]


def test_match_expression_quotes_each_term():
    assert route.match_expression(["a", "b"], ["name", "body"]) == '{name body} : ("a" OR "b")'


# --- ordering --------------------------------------------------------------


def test_ties_break_by_name_regardless_of_creation_order(small_corpus):
    for name in ("zeta-job", "mid-job", "alpha-job"):
        small_corpus.skill("atomic", name, description="Frobnicate the widgets carefully before shipping them.",
                           body="# Job\n\nFrobnicate.\n")
    conn = index_skills.build_memory(small_corpus.load())
    expected = ["alpha-job", "mid-job", "zeta-job"]
    for _ in range(3):
        assert names(route.route(conn, "frobnicate", k=10)) == expected
    assert names(route.route(conn, "frobnicate", k=10)) == names(
        route.route(index_skills.build_memory(small_corpus.load()), "frobnicate", k=10)
    )


# --- open_index ------------------------------------------------------------


def test_open_index_builds_a_missing_database(corpus, tmp_path):
    db = tmp_path / "out" / "skills.db"
    conn = index_skills.open_index(corpus, db)
    assert db.is_file()
    assert names(route.route(conn, "review diff"))[0] == "review-diff"


def test_open_index_defaults_to_data_skills_db(corpus):
    index_skills.open_index(corpus).close()
    assert (corpus.root / "data" / "skills.db").is_file()


def test_open_index_reuses_a_fresh_database(corpus, tmp_path):
    db = tmp_path / "skills.db"
    first = index_skills.open_index(corpus, db)
    first.execute("INSERT INTO meta VALUES ('marker', '1')")
    first.commit()
    first.close()
    second = index_skills.open_index(corpus, db)
    assert second.execute("SELECT value FROM meta WHERE key = 'marker'").fetchone() == ("1",)


def test_open_index_rebuilds_a_stale_database(small_corpus, tmp_path):
    db = tmp_path / "skills.db"
    first = index_skills.open_index(small_corpus.load(), db)
    first.execute("INSERT INTO meta VALUES ('marker', '1')")
    first.commit()
    first.close()
    assert route.route(index_skills.open_index(small_corpus.load(), db), "frobnicate") == []

    small_corpus.skill("atomic", "review-diff", metadata={"tags": "review, diff"},
                       description="Frobnicate a diff or pull request for bugs and missing tests.")
    conn = index_skills.open_index(small_corpus.load(), db)
    assert conn.execute("SELECT value FROM meta WHERE key = 'marker'").fetchone() is None
    assert names(route.route(conn, "frobnicate")) == ["review-diff"]


def test_open_index_rebuilds_when_a_config_file_changes(corpus, tmp_path):
    db = tmp_path / "skills.db"
    index_skills.open_index(corpus, db).close()
    with (corpus.root / "skills.toml").open("a", encoding="utf-8") as handle:
        handle.write("\n# edited\n")
    conn = index_skills.open_index(skilllib.load_corpus(corpus.root), db)
    assert conn.execute("SELECT value FROM meta WHERE key = 'fingerprint'").fetchone()[0].startswith(
        index_skills.INDEX_VERSION
    )


def test_open_index_rebuilds_a_corrupt_database(corpus, tmp_path):
    db = tmp_path / "skills.db"
    db.write_bytes(b"this is not a sqlite database" * 100)
    conn = index_skills.open_index(corpus, db)
    assert names(route.route(conn, "review diff"))[0] == "review-diff"
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM skills").fetchone()[0] == 7


def test_open_index_rebuilds_a_database_without_a_meta_table(corpus, tmp_path):
    db = tmp_path / "skills.db"
    sqlite3.connect(db).close()
    conn = index_skills.open_index(corpus, db)
    assert names(route.route(conn, "review diff"))[0] == "review-diff"


def test_write_index_replaces_the_file_and_leaves_no_temp_files(corpus, tmp_path):
    db = tmp_path / "out" / "skills.db"
    first = index_skills.write_index(corpus, db)
    second = index_skills.write_index(corpus, db)
    assert first == second
    assert [p.name for p in db.parent.iterdir()] == ["skills.db"]


# --- the index and lint commands -------------------------------------------


def test_index_command_writes_the_database_for_a_valid_corpus(small_corpus, capsys):
    assert cli(small_corpus.root, "index") == 0
    assert (small_corpus.root / "data" / "skills.db").is_file()
    assert "indexed 7 skills" in capsys.readouterr().out


def test_lint_command_passes_without_writing_a_database(small_corpus, capsys):
    assert cli(small_corpus.root, "lint") == 0
    assert not (small_corpus.root / "data").exists()
    assert "checked 7 skills" in capsys.readouterr().out


def test_index_command_fails_on_a_broken_corpus_and_writes_nothing(small_corpus, capsys):
    small_corpus.skill("atomic", "broken", raw="no frontmatter\n")
    assert cli(small_corpus.root, "index") == 1
    assert not (small_corpus.root / "data").exists()
    err = capsys.readouterr().err
    assert "error[frontmatter]" in err
    assert "index not written" in err


def test_lint_command_fails_on_a_broken_corpus(small_corpus, capsys):
    small_corpus.skill("atomic", "broken", raw="no frontmatter\n")
    assert cli(small_corpus.root, "lint") == 1
    assert "error[frontmatter]" in capsys.readouterr().err


def test_strict_turns_warnings_into_failures(small_corpus):
    small_corpus.skill("routers", "tiny", description="Too short.", metadata={"routes": "review-diff"})
    assert cli(small_corpus.root, "lint") == 0
    assert cli(small_corpus.root, "lint", "--strict") == 1


def test_index_command_honours_db_and_json(small_corpus, tmp_path, capsys):
    db = tmp_path / "elsewhere" / "skills.db"
    assert cli(small_corpus.root, "index", "--db", str(db), "--json") == 0
    assert db.is_file()
    assert '"skills": 7' in capsys.readouterr().out
