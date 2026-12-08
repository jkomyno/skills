"""Attribution entries, the per-skill policy check, and the top-level index."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

import attribution
import skilllib
from attribution import Entry
from conftest import REPO

SOURCE = "https://github.com/acme/skills/tree/0123abc/skills/checklist"
FIELDS = {"upstream-name": "checklist", "authors": "Jane Doe", "license": "MIT", "retrieved": "2026-12-08",
          "commit": "0123abc"}
ADAPTED = "- Kept the review checklist.\n- Dropped the harness-specific sections."
MIT_TEXT = "MIT License\n\nPermission is hereby granted, free of charge, to any person obtaining a copy.\n"


def entry_text(source: str = SOURCE, **overrides: str) -> str:
    adapted = overrides.pop("adapted", ADAPTED)
    return attribution.render_entry(source, {**FIELDS, **overrides}, adapted)


def attribution_file(*entries: str) -> str:
    return attribution.render_file(list(entries) or [entry_text()])


def with_index(builder) -> None:
    """Copy the repository's policy file into the temporary root with an empty index."""
    text = (REPO / "ATTRIBUTION.md").read_text("utf-8")
    pattern = re.compile(f"{re.escape(attribution.INDEX_START)}.*?{re.escape(attribution.INDEX_END)}", re.S)
    empty = f"{attribution.INDEX_START}\nNo adapted skills yet.\n{attribution.INDEX_END}"
    builder.write("ATTRIBUTION.md", pattern.sub(lambda _: empty, text))


def adapted_skill(builder, name: str = "checklist", *, text: str | None = None, notice: str | None = MIT_TEXT,
                  sync: bool = True):
    """An adapted atomic skill with its attribution file and, unless notice is None, LICENSE.upstream.

    The top-level index is regenerated afterwards unless sync is False.
    """
    directory = builder.skill("atomic", name, metadata={"origin": "adapted"})
    builder.write(f"skills/atomic/{name}/ATTRIBUTION.md", text if text is not None else attribution_file())
    if notice is not None:
        builder.write(f"skills/atomic/{name}/LICENSE.upstream", notice)
    if sync:
        attribution.write_index(builder.load())
    return directory


@pytest.fixture
def indexed(builder):
    with_index(builder)
    return builder


def problems_of(builder) -> list[str]:
    return [str(p) for p in attribution.check(builder.load())]


def only(builder) -> str:
    found = problems_of(builder)
    assert len(found) == 1, found
    return found[0]


def run_cli(root: Path, *argv: str) -> int:
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    attribution.register(sub)
    args = parser.parse_args(["--root", str(root), "attribution", *argv])
    return args.func(args)


# --- the repository's own policy file --------------------------------------


def test_repository_policy_file_has_index_markers():
    text = (REPO / "ATTRIBUTION.md").read_text("utf-8")
    assert attribution._read_index(text) is not None


# --- parse and render ------------------------------------------------------


def test_render_entry_orders_fields_and_skips_empty_ones():
    text = attribution.render_entry(SOURCE, {**FIELDS, "commit": "", "note": "x", "authors": "Jane Doe"}, ADAPTED)
    lines = text.splitlines()
    assert lines[0] == f"## {SOURCE}"
    assert [ln for ln in lines if ln.startswith("- ")][:4] == [
        "- upstream-name: checklist", "- authors: Jane Doe", "- license: MIT", "- retrieved: 2026-12-08"]
    assert "- note: x" in lines
    assert "commit" not in text
    assert text.endswith("\n")


def test_one_entry_round_trips():
    parsed = attribution.parse_entries(attribution_file())
    assert parsed == [Entry(SOURCE, FIELDS, ADAPTED)]
    assert parsed[0].license == "MIT"


def test_two_entries_round_trip():
    second = entry_text("https://example.org/other.md", authors="Sam Roe", license="ISC", commit="",
                        adapted="- Borrowed the opening paragraph.")
    text = attribution_file(entry_text(), second)
    parsed = attribution.parse_entries(text)
    assert [e.source for e in parsed] == [SOURCE, "https://example.org/other.md"]
    assert parsed[1].fields == {"upstream-name": "checklist", "authors": "Sam Roe", "license": "ISC",
                                "retrieved": "2026-12-08"}
    assert parsed[1].adapted == "- Borrowed the opening paragraph."
    assert parsed[0].adapted == ADAPTED


def test_render_file_starts_with_a_title():
    assert attribution_file().startswith("# Attribution\n\n## ")


def test_parse_entries_ignores_text_before_the_first_entry_and_handles_crlf():
    text = "# Attribution\n\nSome intro.\n\n" + entry_text()
    assert len(attribution.parse_entries(text.replace("\n", "\r\n"))) == 1


def test_parse_entries_returns_nothing_for_a_file_without_entries():
    assert attribution.parse_entries("# Attribution\n\nNothing here.\n") == []


def test_what_was_adapted_heading_is_not_mistaken_for_an_entry():
    assert [e.source for e in attribution.parse_entries(attribution_file())] == [SOURCE]


# --- entry_problems --------------------------------------------------------


def make_entry(**overrides: str) -> Entry:
    fields = {**FIELDS, **overrides}
    return Entry(SOURCE, {k: v for k, v in fields.items() if v is not None}, ADAPTED)


def test_valid_entry_has_no_problems():
    assert attribution.entry_problems(make_entry()) == []


@pytest.mark.parametrize("key", ["authors", "license", "retrieved"])
def test_missing_required_field_is_reported(key):
    entry = Entry(SOURCE, {k: v for k, v in FIELDS.items() if k != key}, ADAPTED)
    assert f"'{key}' is missing" in attribution.entry_problems(entry)


@pytest.mark.parametrize("key", ["authors", "license", "retrieved"])
def test_todo_in_a_required_field_counts_as_missing(key):
    assert f"'{key}' is missing" in attribution.entry_problems(make_entry(**{key: "TODO"}))


def test_todo_left_in_what_was_adapted_is_reported():
    entry = Entry(SOURCE, FIELDS, "- TODO: say what was kept, what was changed, and what was dropped.")
    assert any("no TODO left" in p for p in attribution.entry_problems(entry))


@pytest.mark.parametrize("text", ["", "-", "- \n* \n"])
def test_empty_what_was_adapted_is_reported(text):
    assert any("must describe" in p for p in attribution.entry_problems(Entry(SOURCE, FIELDS, text)))


@pytest.mark.parametrize("license_id", ["UNKNOWN", "unknown", "NOASSERTION", "none"])
def test_unknown_license_is_reported(license_id):
    found = attribution.entry_problems(make_entry(license=license_id))
    assert found == ["license is unknown; material without a license cannot be adapted"]


def test_missing_license_is_not_also_reported_as_unknown():
    entry = Entry(SOURCE, {k: v for k, v in FIELDS.items() if k != "license"}, ADAPTED)
    assert attribution.entry_problems(entry) == ["'license' is missing"]


@pytest.mark.parametrize("date", ["08/12/2026", "2026-13-01", "yesterday"])
def test_bad_date_is_reported(date):
    found = attribution.entry_problems(make_entry(retrieved=date))
    assert len(found) == 1 and "ISO date" in found[0] and date in found[0]


# --- check -----------------------------------------------------------------


def test_fully_valid_adapted_skill_passes(indexed):
    adapted_skill(indexed)
    assert problems_of(indexed) == []


def test_corpus_with_only_original_skills_passes(small_corpus):
    with_index(small_corpus)
    assert problems_of(small_corpus) == []


def test_original_skill_with_a_stray_attribution_file_fails(indexed):
    indexed.skill("atomic", "plain")
    indexed.write("skills/atomic/plain/ATTRIBUTION.md", attribution_file())
    message = only(indexed)
    assert "skills/atomic/plain/ATTRIBUTION.md" in message
    assert "origin is not 'adapted'" in message


def test_adapted_skill_without_attribution_fails(indexed):
    indexed.skill("atomic", "checklist", metadata={"origin": "adapted"})
    assert "adapted skill has no ATTRIBUTION.md" in only(indexed)


def test_attribution_file_without_entries_fails(indexed):
    adapted_skill(indexed, text="# Attribution\n\nCopied from somewhere.\n")
    assert "no '## <source>' entry found" in only(indexed)


def test_notice_license_without_license_upstream_fails(indexed):
    adapted_skill(indexed, notice=None)
    message = only(indexed)
    assert "MIT requires its notice to travel with the copy" in message
    assert "LICENSE.upstream" in message


def test_blank_license_upstream_does_not_count(indexed):
    adapted_skill(indexed, notice="  \n")
    assert "LICENSE.upstream" in only(indexed)


def test_notice_license_match_ignores_case(indexed):
    adapted_skill(indexed, text=attribution_file(entry_text(license="apache-2.0")), notice=None)
    assert "requires its notice" in only(indexed)


def test_license_outside_the_notice_list_needs_no_license_upstream(indexed):
    adapted_skill(indexed, text=attribution_file(entry_text(license="CC0-1.0")), notice=None)
    assert problems_of(indexed) == []


def test_every_entry_is_checked_and_named_in_the_message(indexed):
    bad = entry_text("https://example.org/other.md", authors="TODO")
    adapted_skill(indexed, text=attribution_file(entry_text(), bad))
    message = only(indexed)
    assert "https://example.org/other.md: 'authors' is missing" in message


def test_stale_top_level_index_fails_until_rewritten(indexed):
    adapted_skill(indexed, sync=False)
    assert "index is out of date" in only(indexed)
    assert attribution.write_index(indexed.load()) is True
    assert problems_of(indexed) == []


def test_index_listing_a_removed_skill_is_stale(indexed):
    adapted_skill(indexed)
    (indexed.root / "skills" / "atomic" / "checklist" / "SKILL.md").unlink()
    (indexed.root / "skills" / "atomic" / "checklist" / "ATTRIBUTION.md").unlink()
    assert "index is out of date" in only(indexed)


def test_missing_index_markers_fail(indexed):
    indexed.write("ATTRIBUTION.md", "# Attribution\n\nNo markers here.\n")
    message = only(indexed)
    assert "index markers" in message and attribution.INDEX_START in message


def test_markers_in_the_wrong_order_fail(indexed):
    indexed.write("ATTRIBUTION.md", f"{attribution.INDEX_END}\n{attribution.INDEX_START}\n")
    assert "index markers" in only(indexed)


def test_missing_top_level_file_fails(builder):
    assert "top-level policy file is missing" in only(builder)


# --- render_index and write_index ------------------------------------------


def test_render_index_is_a_placeholder_without_adapted_skills(small_corpus):
    assert attribution.render_index(small_corpus.load()) == "No adapted skills yet."


def test_render_index_lists_adapted_skills_only(indexed):
    indexed.skill("atomic", "plain")
    adapted_skill(indexed)
    index = attribution.render_index(indexed.load())
    row = f"| [`checklist`](skills/atomic/checklist/ATTRIBUTION.md) | <{SOURCE}> | Jane Doe | MIT | 2026-12-08 |"
    assert row in index
    assert "plain" not in index
    assert index.splitlines()[0].startswith("| Skill | Source")
    assert len(index.splitlines()) == 3


def test_render_index_has_one_row_per_entry_sorted_by_skill_name(indexed):
    second = entry_text("skills/local-copy", authors="Sam Roe")
    adapted_skill(indexed, "zulu", text=attribution_file(entry_text(), second))
    adapted_skill(indexed, "alpha")
    rows = attribution.render_index(indexed.load()).splitlines()[2:]
    assert [row.split("|")[1].strip() for row in rows] == [
        "[`alpha`](skills/atomic/alpha/ATTRIBUTION.md)",
        "[`zulu`](skills/atomic/zulu/ATTRIBUTION.md)",
        "[`zulu`](skills/atomic/zulu/ATTRIBUTION.md)",
    ]
    assert "| `skills/local-copy` |" in rows[2]


def test_write_index_updates_the_file_once_then_is_a_no_op(indexed):
    adapted_skill(indexed, sync=False)
    path = indexed.root / "ATTRIBUTION.md"
    before = path.read_text("utf-8")
    assert attribution.write_index(indexed.load()) is True
    after = path.read_text("utf-8")
    assert after != before
    assert "[`checklist`]" in after
    assert "No adapted skills yet." not in after
    assert before.split(attribution.INDEX_START)[0] == after.split(attribution.INDEX_START)[0]
    assert attribution.write_index(indexed.load()) is False
    assert path.read_text("utf-8") == after


def test_write_index_without_markers_stops(indexed):
    indexed.write("ATTRIBUTION.md", "# Attribution\n")
    with pytest.raises(SystemExit) as stopped:
        attribution.write_index(indexed.load())
    assert "index markers not found" in str(stopped.value)


# --- command line ----------------------------------------------------------


def test_cli_passes_on_a_clean_corpus(indexed, capsys):
    indexed.skill("atomic", "plain")
    adapted_skill(indexed)
    assert run_cli(indexed.root) == 0
    assert capsys.readouterr().out.strip() == "attribution ok: 1 adapted, 1 original"


def test_cli_accepts_the_check_flag(indexed, capsys):
    assert run_cli(indexed.root, "--check") == 0
    assert "attribution ok: 0 adapted, 0 original" in capsys.readouterr().out


def test_cli_exits_one_and_prints_problems(indexed, capsys):
    indexed.skill("atomic", "checklist", metadata={"origin": "adapted"})
    assert run_cli(indexed.root) == 1
    captured = capsys.readouterr()
    assert "adapted skill has no ATTRIBUTION.md" in captured.err
    assert captured.out == ""


def test_cli_write_regenerates_the_index_then_checks(indexed, capsys):
    adapted_skill(indexed, sync=False)
    assert run_cli(indexed.root, "--write") == 0
    assert "index updated" in capsys.readouterr().out
    assert run_cli(indexed.root, "--write") == 0
    assert "already current" in capsys.readouterr().out


def test_cli_write_still_fails_when_a_skill_is_broken(indexed, capsys):
    adapted_skill(indexed, notice=None)
    assert run_cli(indexed.root, "--write") == 1
    assert "LICENSE.upstream" in capsys.readouterr().err


def test_cli_check_and_write_are_mutually_exclusive(indexed):
    with pytest.raises(SystemExit) as stopped:
        run_cli(indexed.root, "--check", "--write")
    assert stopped.value.code == 2


# --- known defects ---------------------------------------------------------


def test_check_reports_a_non_utf8_attribution_file_instead_of_crashing(indexed):
    adapted_skill(indexed)
    (indexed.root / "skills" / "atomic" / "checklist" / "ATTRIBUTION.md").write_bytes(b"## s\n\xff\xfe\n")
    assert any("ATTRIBUTION.md" in p for p in problems_of(indexed))


def test_write_index_without_the_policy_file_stops_cleanly(builder):
    with pytest.raises(SystemExit):
        attribution.write_index(builder.load())
