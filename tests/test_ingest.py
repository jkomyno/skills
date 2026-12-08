"""Staging third-party skills: fetch, normalise, propose, accept, reject."""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import re
import shutil
import subprocess
import types
from pathlib import Path

import pytest

import attribution
import ingest
import skilllib
from conftest import REPO

TODAY = datetime.date(2026, 12, 8)
FENCE = "`" * 3

MIT_TEXT = ("MIT License\n\nCopyright (c) 2026 Jane Doe\n\nPermission is hereby granted, free of charge, to any "
            "person obtaining a copy of this software and associated documentation files.\n")
APACHE_TEXT = "Apache License\nVersion 2.0, January 2004\nhttp://www.apache.org/licenses/\n"
BSD2_TEXT = ("Redistribution and use in source and binary forms, with or without modification, are permitted "
             "provided that the following conditions are met.\n")
BSD3_TEXT = BSD2_TEXT + "Neither the name of the copyright holder nor the names of its contributors may be used.\n"
ISC_TEXT = "ISC License\n\nPermission to use, copy, modify, and/or distribute this software for any purpose.\n"

PDF_DESCRIPTION = "Extract tables from PDF files and scans. Use when asked to pull tabular data out of a PDF."
PDF_BODY = ("# PDF tables\n\nOpen the PDF, locate every table, and export each one as CSV rows with the header "
            "preserved. Verify column counts against the source page.\n")
REVIEW_DIFF_BODY = "# Review a diff\n\nRead every hunk. Look for bugs, regressions, and untested branches.\n"
SECURITY = ("## Security checks\n\nCheck input validation, authentication boundaries, secrets committed in the diff, "
            "injection risks, unsafe deserialization of untrusted payloads, and dependency upgrades before "
            "approving.\n")
PERFORMANCE = ("## Performance checks\n\nMeasure allocation hot spots, quadratic loops, blocking calls inside async "
               "handlers, chatty network requests, and missing database indexes before approving the change.\n")
FILLED = "- Kept the extraction steps and rewrote the description."


# --- builders --------------------------------------------------------------


def upstream(base: Path, name: str, *, description: str = PDF_DESCRIPTION, body: str = PDF_BODY,
             frontmatter: str = "author: Jane Doe\n", license_text: str | None = MIT_TEXT,
             files: dict[str, str] | None = None) -> Path:
    """A local skill directory laid out the way an upstream repository would hold it."""
    directory = base / "upstream" / name
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n{frontmatter}---\n\n{body}", "utf-8")
    if license_text is not None:
        (directory / "LICENSE").write_text(license_text, "utf-8")
    for rel, text in (files or {}).items():
        (directory / rel).parent.mkdir(parents=True, exist_ok=True)
        (directory / rel).write_text(text, "utf-8")
    return directory


def tree(root: Path, skip: tuple[str, ...] = ("staging", "upstream", ".git")) -> dict[str, bytes | None]:
    """Every path under root with its bytes (None for a directory), leaving out the skipped top-level names."""
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in sorted(root.rglob("*")) if p.relative_to(root).parts[0] not in skip}


def without(files: dict[str, bytes | None], prefix: str) -> dict[str, bytes | None]:
    return {path: data for path, data in files.items() if not path.startswith(prefix)}


def fill_attribution(stage_dir: Path, text: str = FILLED) -> None:
    path = stage_dir / "skill" / "ATTRIBUTION.md"
    path.write_text(path.read_text("utf-8").replace(ingest.ADAPTED_TODO, text), "utf-8")


def stage_new(builder, source: Path, **kwargs) -> Path:
    return ingest.stage(builder.load(), str(source), today=TODAY, **kwargs)


def accepted(builder, name: str, **kwargs) -> int:
    return ingest.accept(builder.load(), name, **kwargs)


def run_cli(root: Path, *argv: str) -> int:
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    ingest.register(sub)
    args = parser.parse_args(["--root", str(root), *argv])
    return args.func(args)


def terminal(monkeypatch, *, tty: bool, answers: tuple[str, ...] = ()) -> None:
    monkeypatch.setattr(ingest.sys, "stdin", types.SimpleNamespace(isatty=lambda: tty))
    replies = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(replies))


@pytest.fixture
def repo(small_corpus):
    """small_corpus plus the repository's top-level ATTRIBUTION.md with an empty index."""
    text = (REPO / "ATTRIBUTION.md").read_text("utf-8")
    pattern = re.compile(f"{re.escape(attribution.INDEX_START)}.*?{re.escape(attribution.INDEX_END)}", re.S)
    empty = f"{attribution.INDEX_START}\nNo adapted skills yet.\n{attribution.INDEX_END}"
    small_corpus.write("ATTRIBUTION.md", pattern.sub(lambda _: empty, text))
    return small_corpus


@pytest.fixture
def git_repo(repo):
    """repo, initialised as a git repository; skips when git is unavailable."""
    if shutil.which("git") is None:
        pytest.skip("git is not available")
    subprocess.run(["git", "init", "-q"], cwd=repo.root, check=True, capture_output=True)
    return repo


def condense_source(base: Path, name: str = "code-review-pro", extra: str = SECURITY) -> Path:
    return upstream(base, name, description="Review a diff for bugs and security problems. Use for any code review.",
                    body=REVIEW_DIFF_BODY + "\n" + extra)


# --- detect_license and slugify --------------------------------------------


@pytest.mark.parametrize(("text", "expected"), [
    (MIT_TEXT, "MIT"),
    ("Permission is hereby granted, free of charge, to any person obtaining a copy", "MIT"),
    (APACHE_TEXT, "Apache-2.0"),
    (BSD2_TEXT, "BSD-2-Clause"),
    (BSD3_TEXT, "BSD-3-Clause"),
    (ISC_TEXT, "ISC"),
    ("Mozilla Public License Version 2.0", "MPL-2.0"),
    ("GNU GENERAL PUBLIC LICENSE Version 3", "GPL-3.0"),
    ("GNU Lesser General Public License version 2.1", "LGPL-2.1"),
    ("This is free and unencumbered software released into the public domain.", "Unlicense"),
    ("", "UNKNOWN"),
    ("   \n\t ", "UNKNOWN"),
    ("All rights reserved. Do not copy.", "UNKNOWN"),
])
def test_detect_license(text, expected):
    assert ingest.detect_license(text) == expected


def test_detect_license_ignores_line_wrapping_and_case():
    assert ingest.detect_license("APACHE\nLICENSE\n   VERSION\n2.0") == "Apache-2.0"


@pytest.mark.parametrize(("text", "expected"), [
    ("My Cool Skill!", "my-cool-skill"),
    ("  --PDF__tables--  ", "pdf-tables"),
    ("already-a-slug", "already-a-slug"),
    ("!!!", ""),
    ("a" * 63 + " b", "a" * 63),
    ("../../etc/passwd", "etc-passwd"),
])
def test_slugify(text, expected):
    assert ingest.slugify(text) == expected


def test_slugify_output_never_exceeds_the_name_limit():
    assert len(ingest.slugify("word " * 40)) <= skilllib.MAX_NAME_CHARS


# --- fetching --------------------------------------------------------------


def test_fetch_rejects_plain_http(tmp_path):
    with pytest.raises(SystemExit) as stopped:
        ingest.fetch("http://example.org/SKILL.md", tmp_path)
    assert "plain http" in str(stopped.value)


def test_fetch_rejects_a_path_without_skill_md(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit) as stopped:
        ingest.fetch(str(tmp_path / "empty"), tmp_path)
    assert "no SKILL.md" in str(stopped.value)


def test_fetch_rejects_a_missing_path(tmp_path):
    with pytest.raises(SystemExit):
        ingest.fetch(str(tmp_path / "nowhere"), tmp_path)


def test_fetch_local_directory_and_skill_file_are_equivalent(tmp_path):
    directory = upstream(tmp_path, "pdf-tables")
    by_dir = ingest.fetch(str(directory), tmp_path)
    by_file = ingest.fetch(str(directory / "SKILL.md"), tmp_path)
    assert by_dir.directory == by_file.directory == directory.resolve()
    assert by_dir.source == str(directory)
    assert by_dir.license_text == MIT_TEXT
    assert by_dir.commit == "" and by_dir.owner == ""


def test_fetch_finds_a_license_in_the_enclosing_repository(tmp_path):
    repo_root = tmp_path / "repo"
    skill = upstream(repo_root, "pdf-tables", license_text=None)
    (repo_root / ".git").mkdir()
    (repo_root / "LICENSE").write_text(ISC_TEXT, "utf-8")
    assert ingest.detect_license(ingest.fetch(str(skill), tmp_path).license_text) == "ISC"


def test_fetch_does_not_look_for_a_license_outside_a_repository(tmp_path):
    (tmp_path / "LICENSE").write_text(MIT_TEXT, "utf-8")
    skill = upstream(tmp_path, "pdf-tables", license_text=None)
    assert ingest.fetch(str(skill), tmp_path).license_text == ""


def test_fetch_ignores_a_symlinked_license(tmp_path):
    outside = tmp_path / "elsewhere.txt"
    outside.write_text(MIT_TEXT, "utf-8")
    skill = upstream(tmp_path, "pdf-tables", license_text=None)
    os.symlink(outside, skill / "LICENSE")
    assert ingest.fetch(str(skill), tmp_path).license_text == ""


def test_fetch_routes_https_urls_to_the_raw_fetcher(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(ingest, "_fetch_raw", lambda url, workdir: seen.append((url, workdir)) or "raw")
    assert ingest.fetch("https://example.org/skills/SKILL.md", tmp_path) == "raw"
    assert seen == [("https://example.org/skills/SKILL.md", tmp_path)]


def test_fetch_routes_github_urls_to_the_git_fetcher(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(ingest, "_fetch_github", lambda match, workdir: seen.append(match["path"]) or "git")
    assert ingest.fetch("https://github.com/acme/skills/tree/main/skills/pdf", tmp_path) == "git"
    assert seen == ["skills/pdf"]


class FakeResponse:
    def __init__(self, data: bytes):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, limit: int) -> bytes:
        return self.data[:limit]


def test_fetch_raw_writes_the_downloaded_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest.urllib.request, "urlopen", lambda request, timeout: FakeResponse(b"---\n---\nbody"))
    fetched = ingest.fetch("https://example.org/dir/SKILL.md", tmp_path)
    assert (fetched.directory / "SKILL.md").read_bytes() == b"---\n---\nbody"
    assert fetched.source == "https://example.org/dir/SKILL.md"
    assert fetched.owner == "example.org"


def test_fetch_raw_rejects_an_oversized_download(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "MAX_RAW_BYTES", 8)
    monkeypatch.setattr(ingest.urllib.request, "urlopen", lambda request, timeout: FakeResponse(b"x" * 100))
    with pytest.raises(SystemExit) as stopped:
        ingest.fetch("https://example.org/SKILL.md", tmp_path)
    assert "larger than" in str(stopped.value)


@pytest.mark.parametrize(("url", "owner", "repo_name", "ref", "path"), [
    ("https://github.com/acme/skills", "acme", "skills", None, None),
    ("https://github.com/acme/skills/", "acme", "skills", None, None),
    ("https://github.com/acme/skills.git", "acme", "skills", None, None),
    ("https://github.com/acme/my.skills-repo", "acme", "my.skills-repo", None, None),
    ("https://github.com/acme/skills/tree/main", "acme", "skills", "main", None),
    ("https://github.com/acme/skills/tree/main/", "acme", "skills", "main", None),
    ("https://github.com/acme/skills/tree/main/skills/pdf", "acme", "skills", "main", "skills/pdf"),
    ("https://github.com/acme/skills/tree/main/skills/pdf/", "acme", "skills", "main", "skills/pdf"),
    ("https://github.com/acme/skills.git/tree/v1.2/skills/pdf", "acme", "skills", "v1.2", "skills/pdf"),
    ("https://github.com/acme/skills/tree/0123abc/a", "acme", "skills", "0123abc", "a"),
    ("https://github.com/acme/skills/blob/main/skills/pdf/SKILL.md", "acme", "skills", "main",
     "skills/pdf/SKILL.md"),
    ("https://github.com/acme/skills/blob/main/SKILL.md", "acme", "skills", "main", "SKILL.md"),
])
def test_github_url_parses(url, owner, repo_name, ref, path):
    match = ingest._GITHUB_RE.match(url)
    assert match is not None
    assert (match["owner"], match["repo"], match["ref"], match["path"] or None) == (owner, repo_name, ref, path)


@pytest.mark.parametrize("url", [
    "http://github.com/acme/skills",
    "https://gitlab.com/acme/skills",
    "https://github.com/acme",
    "https://github.com/acme/skills/issues/3",
    "https://example.org/github.com/acme/skills",
    "acme/skills",
])
def test_non_github_urls_do_not_match(url):
    assert ingest._GITHUB_RE.match(url) is None


# --- copy_tree -------------------------------------------------------------


def test_copy_tree_copies_regular_files_only(tmp_path):
    source = tmp_path / "src"
    (source / "references").mkdir(parents=True)
    (source / ".git").mkdir()
    (source / "references" / ".git").mkdir()
    (source / "SKILL.md").write_text("skill", "utf-8")
    (source / "references" / "a.md").write_text("a", "utf-8")
    (source / ".git" / "config").write_text("secret", "utf-8")
    (source / "references" / ".git" / "HEAD").write_text("ref", "utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "passwd").write_text("root", "utf-8")
    os.symlink(outside / "passwd", source / "link.md")
    os.symlink(outside, source / "linked-dir")
    dest = tmp_path / "dest"
    copied = ingest.copy_tree(source, dest)
    assert copied == ["SKILL.md", "references/a.md"]
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()) == copied
    assert not (dest / "link.md").exists() and not (dest / "linked-dir").exists()


def test_copy_tree_enforces_the_file_limit(tmp_path, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    for i in range(3):
        (source / f"f{i}.md").write_text("x", "utf-8")
    monkeypatch.setattr(ingest, "MAX_FILES", 2)
    with pytest.raises(SystemExit) as stopped:
        ingest.copy_tree(source, tmp_path / "dest")
    assert "more than 2 files" in str(stopped.value)


def test_copy_tree_allows_exactly_the_file_limit(tmp_path, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    for i in range(2):
        (source / f"f{i}.md").write_text("x", "utf-8")
    monkeypatch.setattr(ingest, "MAX_FILES", 2)
    assert len(ingest.copy_tree(source, tmp_path / "dest")) == 2


def test_copy_tree_enforces_the_size_limit(tmp_path, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    (source / "big.bin").write_bytes(b"x" * 100)
    monkeypatch.setattr(ingest, "MAX_BYTES", 99)
    with pytest.raises(SystemExit):
        ingest.copy_tree(source, tmp_path / "dest")


# --- normalise -------------------------------------------------------------


def normalise(tmp_path, name: str = "pdf-tables", *, new_name: str | None = None, tier: str = "atomic",
              requires_cli: str | None = None, **kwargs):
    directory = upstream(tmp_path, name, **kwargs)
    return ingest.normalise(ingest.fetch(str(directory), tmp_path), new_name, tier, requires_cli)


def test_normalise_keeps_portable_keys_and_records_dropped_ones(tmp_path):
    frontmatter, body, facts = normalise(
        tmp_path,
        frontmatter=("license: MIT\ncompatibility: Needs poppler\nallowed-tools: Bash(pdftotext:*)\n"
                     "version: 1.2.0\nargument-hint: file\nmodel: opus\n"
                     "metadata:\n  author: Sam Roe\n  tags: pdf, tables\n"))
    assert frontmatter == {
        "name": "pdf-tables", "description": PDF_DESCRIPTION, "license": "MIT", "compatibility": "Needs poppler",
        "allowed-tools": "Bash(pdftotext:*)", "disable-model-invocation": True,
        "metadata": {"origin": "adapted", "tags": "pdf, tables"},
    }
    assert body.startswith("# PDF tables")
    assert facts["dropped_keys"] == ["argument-hint", "model", "version"]
    assert facts["upstream_name"] == "pdf-tables"
    assert facts["authors"] == "Sam Roe"
    assert facts["license"] == "MIT"


def test_normalise_forces_origin_adapted_and_the_hide_flag(tmp_path):
    frontmatter, _, facts = normalise(
        tmp_path, frontmatter="disable-model-invocation: false\nmetadata:\n  origin: original\n  tags: [pdf, tables]\n")
    assert frontmatter["disable-model-invocation"] is True
    assert frontmatter["metadata"] == {"origin": "adapted", "tags": "pdf, tables"}
    assert "disable-model-invocation" not in facts["dropped_keys"]


def test_normalise_collapses_a_multiline_description(tmp_path):
    directory = upstream(tmp_path, "pdf-tables")
    (directory / "SKILL.md").write_text(
        "---\nname: pdf-tables\ndescription: >\n  Extract tables\n  from PDFs.\n---\n\nBody.\n", "utf-8")
    frontmatter, _, _ = ingest.normalise(ingest.fetch(str(directory), tmp_path), None, "atomic", None)
    assert frontmatter["description"] == "Extract tables from PDFs."


def test_normalise_accepts_upstream_frontmatter_strict_parsing_rejects(tmp_path):
    description = "Extract tables: PDFs, scans, and images. Use for tabular data # not prose."
    directory = upstream(tmp_path, "pdf-tables", description=description)
    raw, _ = skilllib.split_frontmatter((directory / "SKILL.md").read_text("utf-8"))
    with pytest.raises(skilllib.FrontmatterError):
        skilllib.parse_frontmatter(raw)
    frontmatter, body, _ = ingest.normalise(ingest.fetch(str(directory), tmp_path), None, "atomic", None)
    assert frontmatter["description"] == description
    document = skilllib.render_skill(frontmatter, body)
    assert skilllib.parse_frontmatter(skilllib.split_frontmatter(document)[0])["description"] == description


def test_normalise_names_the_skill_from_the_upstream_name_or_the_override(tmp_path):
    assert normalise(tmp_path, "Weird Name!!")[0]["name"] == "weird-name"
    assert normalise(tmp_path / "b", "pdf-tables", new_name="my-pdf")[0]["name"] == "my-pdf"


def test_normalise_falls_back_to_the_directory_name(tmp_path):
    directory = upstream(tmp_path, "from-directory")
    (directory / "SKILL.md").write_text("---\ndescription: Do the thing well enough.\n---\n\nBody.\n", "utf-8")
    assert ingest.normalise(ingest.fetch(str(directory), tmp_path), None, "atomic", None)[0]["name"] == "from-directory"


@pytest.mark.parametrize("name", ["!!!", "Bad_Name"])
def test_normalise_rejects_an_underivable_or_invalid_name(tmp_path, name):
    with pytest.raises(SystemExit) as stopped:
        normalise(tmp_path, "pdf-tables", new_name=name)
    assert "--name" in str(stopped.value)


def test_normalise_derives_requires_cli_for_niche_skills(tmp_path):
    frontmatter, _, _ = normalise(tmp_path, "wrangler-extras", tier="niche")
    assert frontmatter["metadata"]["requires-cli"] == "wrangler"
    explicit, _, _ = normalise(tmp_path / "b", "wrangler-extras", tier="niche", requires_cli="wrangler2")
    assert explicit["metadata"]["requires-cli"] == "wrangler2"


def test_normalise_atomic_skills_have_no_requires_cli(tmp_path):
    assert "requires-cli" not in normalise(tmp_path, "pdf-tables")[0]["metadata"]


def test_normalise_takes_authors_from_frontmatter_then_metadata_then_owner_then_todo(tmp_path):
    assert normalise(tmp_path / "a", frontmatter="author: Jane Doe\n")[2]["authors"] == "Jane Doe"
    assert normalise(tmp_path / "b", frontmatter="metadata:\n  author: Sam Roe\n")[2]["authors"] == "Sam Roe"
    assert normalise(tmp_path / "c", frontmatter="")[2]["authors"] == "TODO"
    directory = upstream(tmp_path / "d", "pdf-tables", frontmatter="")
    fetched = ingest.fetch(str(directory), tmp_path)
    fetched.owner = "acme"
    assert ingest.normalise(fetched, None, "atomic", None)[2]["authors"] == "acme"


def test_normalise_license_comes_from_the_file_then_a_declared_spdx_id(tmp_path):
    def license_of(label: str, text: str | None, frontmatter: str) -> str:
        return normalise(tmp_path / label, license_text=text, frontmatter=frontmatter)[2]["license"]

    assert license_of("a", APACHE_TEXT, "license: MIT\n") == "Apache-2.0"
    assert license_of("b", None, "license: BSD-3-Clause\n") == "BSD-3-Clause"
    assert license_of("c", None, "license: See LICENSE.txt\n") == "UNKNOWN"
    assert license_of("d", None, "") == "UNKNOWN"


# --- sections --------------------------------------------------------------


def test_split_sections_splits_at_headings_up_to_level_three():
    body = "Intro text.\n\n# One\nfirst\n\n## Two\nsecond\n\n### Three\nthird\n\n#### Four\nstays in three\n"
    sections = ingest.split_sections(body)
    assert [section.heading for section in sections] == ["", "# One", "## Two", "### Three"]
    assert sections[0].text == "Intro text."
    assert "#### Four" in sections[3].text


@pytest.mark.parametrize("fence", [FENCE, "~~~", FENCE + "`"])
def test_split_sections_ignores_fenced_examples(fence):
    body = f"# Real\n\n{fence}bash\n# a comment, not a heading\n## also not\n{fence}\n\n## Next\ntext\n"
    sections = ingest.split_sections(body)
    assert [(s.heading, s.text) for s in sections] == [("# Real", ""), ("## Next", "text")]


def test_split_sections_of_an_empty_body_is_empty():
    assert ingest.split_sections("  \n") == []


# --- stage -----------------------------------------------------------------


def test_stage_writes_the_candidate_under_staging(repo, tmp_path):
    source = upstream(tmp_path, "pdf-tables", files={
        "references/guide.md": "# Guide\n", "addenda/claude-code.md": "upstream note\n",
        "agents/openai.yaml": "policy:\n  allow_implicit_invocation: true\n"})
    stage_dir = stage_new(repo, source)
    assert stage_dir == repo.root / "staging" / "pdf-tables"
    assert sorted(p.name for p in stage_dir.iterdir()) == ["PROPOSAL.md", "skill", "stage.json"]
    skill_dir = stage_dir / "skill"

    document = (skill_dir / "SKILL.md").read_text("utf-8")
    frontmatter = skilllib.parse_frontmatter(skilllib.split_frontmatter(document)[0], strict=True)
    assert frontmatter["name"] == "pdf-tables"
    assert frontmatter["disable-model-invocation"] is True
    assert frontmatter["metadata"]["origin"] == "adapted"
    assert "PDF tables" in document

    assert skilllib.openai_yaml_hides(skill_dir)
    assert not (skill_dir / "addenda").exists()
    assert (skill_dir / "references" / "guide.md").read_text("utf-8") == "# Guide\n"
    assert (skill_dir / "LICENSE").read_text("utf-8") == MIT_TEXT
    assert (skill_dir / "LICENSE.upstream").read_text("utf-8") == MIT_TEXT

    entry = attribution.parse_entries((skill_dir / "ATTRIBUTION.md").read_text("utf-8"))[0]
    assert entry.source == str(source)
    assert entry.fields == {"upstream-name": "pdf-tables", "authors": "Jane Doe", "license": "MIT",
                            "retrieved": "2026-12-08"}
    assert "TODO" in entry.adapted and entry.adapted == ingest.ADAPTED_TODO

    info = json.loads((stage_dir / "stage.json").read_text("utf-8"))
    assert info == {"name": "pdf-tables", "tier": "atomic", "mode": "new", "target": None, "source": str(source),
                    "commit": "", "license": "MIT", "upstream_name": "pdf-tables", "staged": "2026-12-08"}
    proposal = (stage_dir / "PROPOSAL.md").read_text("utf-8")
    assert proposal.startswith("# Proposal: pdf-tables")
    assert "## Recommendation" in proposal and "## Closest existing skills" in proposal
    assert "Accept as a new skill" in proposal
    assert "No findings." in proposal


def test_stage_without_a_license_file_writes_no_notice(repo, tmp_path):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables", license_text=None))
    assert not (stage_dir / "skill" / "LICENSE.upstream").exists()


def test_stage_changes_nothing_outside_staging(repo, tmp_path):
    before = tree(repo.root)
    stage_new(repo, upstream(tmp_path, "pdf-tables"))
    stage_new(repo, upstream(tmp_path, "pdf-forms", body=PDF_BODY + "\nFill the form fields.\n"), niche=True)
    assert tree(repo.root) == before


def test_stage_niche_skill_uses_the_niche_tier(repo, tmp_path):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables"), niche=True, requires_cli="pdftotext")
    info = json.loads((stage_dir / "stage.json").read_text("utf-8"))
    assert info["tier"] == "niche"
    skill = skilllib.load_skill(stage_dir / "skill", "niche", repo.root)
    assert skill.requires_cli == ["pdftotext"]
    assert "Decide which router" not in (stage_dir / "PROPOSAL.md").read_text("utf-8")


def test_stage_honours_the_name_override(repo, tmp_path):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables"), name="table-extractor")
    assert stage_dir.name == "table-extractor"
    assert skilllib.load_skill(stage_dir / "skill", "atomic", repo.root).name == "table-extractor"


def test_stage_survives_an_upstream_description_that_strict_yaml_rejects(repo, tmp_path):
    description = "Extract tables: PDFs and scans. Use when asked for tabular data."
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables", description=description))
    skill = skilllib.load_skill(stage_dir / "skill", "atomic", repo.root)
    assert skill.description == description


def test_stage_survives_an_empty_description_and_reports_it(repo, tmp_path):
    source = upstream(tmp_path, "pdf-tables")
    (source / "SKILL.md").write_text("---\nname: pdf-tables\ndescription:\n---\n\n" + PDF_BODY, "utf-8")
    stage_dir = stage_new(repo, source)
    assert skilllib.load_skill(stage_dir / "skill", "atomic", repo.root).description == ""
    assert "error[description]" in (stage_dir / "PROPOSAL.md").read_text("utf-8")


def test_stage_lists_scripts_under_executable_content(repo, tmp_path):
    source = upstream(tmp_path, "pdf-tables", files={
        "scripts/run.sh": "echo hi\n", "helper.py": "print(1)\n", "references/notes.md": "notes\n"})
    proposal = (stage_new(repo, source) / "PROPOSAL.md").read_text("utf-8")
    section = proposal.split("## Executable content", 1)[1].split("\n## ", 1)[0]
    assert "`skill/scripts/run.sh`" in section and "`skill/helper.py`" in section
    assert "notes.md" not in section


def test_stage_without_scripts_has_no_executable_section(repo, tmp_path):
    proposal = (stage_new(repo, upstream(tmp_path, "pdf-tables")) / "PROPOSAL.md").read_text("utf-8")
    assert "Executable content" not in proposal


def test_stage_refuses_a_second_stage_of_the_same_name_without_force(repo, tmp_path):
    source = upstream(tmp_path, "pdf-tables")
    stage_dir = stage_new(repo, source)
    (stage_dir / "skill" / "marker.txt").write_text("mine", "utf-8")
    with pytest.raises(SystemExit) as stopped:
        stage_new(repo, source)
    assert "already staged" in str(stopped.value)
    assert (stage_dir / "skill" / "marker.txt").exists()
    stage_new(repo, source, force=True)
    assert not (stage_dir / "skill" / "marker.txt").exists()
    assert (stage_dir / "stage.json").is_file()


def test_stage_refuses_a_name_that_already_exists_in_the_corpus(repo, tmp_path):
    source = upstream(tmp_path, "review-diff", description="Review a diff for bugs. Use for code review requests.")
    with pytest.raises(SystemExit) as stopped:
        stage_new(repo, source)
    assert "'review-diff' already exists" in str(stopped.value)
    assert not (repo.root / "staging").exists()
    with pytest.raises(SystemExit):
        stage_new(repo, upstream(tmp_path, "pdf-tables"), name="review")


def test_stage_flags_a_near_copy_of_an_existing_skill(repo, tmp_path):
    source = upstream(tmp_path, "diff-reviewer", body=REVIEW_DIFF_BODY,
                      description="Inspect changesets line by line. Use before approving anything at all.")
    proposal = (stage_new(repo, source) / "PROPOSAL.md").read_text("utf-8")
    recommendation = proposal.split("## Recommendation", 1)[1].split("##", 1)[0]
    assert "Condense or reject" in recommendation
    assert "`review-diff`" in recommendation and "--condense --into review-diff" in recommendation
    assert "| `review-diff` | atomic |" in proposal


def test_stage_flags_an_unlicensed_source_as_not_acceptable_yet(repo, tmp_path):
    proposal = (stage_new(repo, upstream(tmp_path, "pdf-tables", license_text=None)) / "PROPOSAL.md").read_text("utf-8")
    assert "Do not accept yet" in proposal
    assert "- License: UNKNOWN" in proposal


def test_unlicensed_source_outranks_an_overlap_warning(repo, tmp_path):
    source = upstream(tmp_path, "diff-reviewer", body=REVIEW_DIFF_BODY, license_text=None)
    assert "Do not accept yet" in (stage_new(repo, source) / "PROPOSAL.md").read_text("utf-8")


# --- condense --------------------------------------------------------------


def test_condense_proposes_uncovered_ideas_and_preserves_the_original(git_repo, tmp_path):
    git_repo.skill("atomic", "review-plan", body="# Review a plan\n\n" + PERFORMANCE)
    git_repo.skill("atomic", "review-diff", body=REVIEW_DIFF_BODY + "\n## Security checks\n\nReview authorization.\n")
    before = tree(git_repo.root)
    source = condense_source(tmp_path, extra="## Security checks\n\nThis section explains code review security. "
                             + SECURITY.split("\n\n", 1)[1] + "\n" + PERFORMANCE
                             + "\n## Grading\n\nShuffle the responses before blind grading to reduce order bias.\n")
    stage_dir = stage_new(git_repo, source, condense=True, into="review-diff")
    target = git_repo.root / "skills/atomic/review-diff/SKILL.md"
    draft = (stage_dir / "target" / "SKILL.md").read_text("utf-8")
    assert draft.count("## Security checks") == 1
    assert "Review authorization.\n\n- Check input validation" in draft
    assert "This section explains" not in draft
    assert "## Grading\n\n- Shuffle the responses" in draft
    assert "Measure allocation hot spots" not in draft
    assert target.read_text("utf-8") == before["skills/atomic/review-diff/SKILL.md"].decode("utf-8")
    assert (stage_dir / "upstream" / "SKILL.md").read_bytes() == (source / "SKILL.md").read_bytes()
    patch = stage_dir / "condense.patch"
    assert "+- Check input validation" in patch.read_text("utf-8")
    subprocess.run(["git", "apply", "--check", str(patch)], cwd=git_repo.root, check=True)
    assert tree(git_repo.root) == before

    info = json.loads((stage_dir / "stage.json").read_text("utf-8"))
    assert (info["mode"], info["target"]) == ("condense", "review-diff")
    proposal = (stage_dir / "PROPOSAL.md").read_text("utf-8")
    assert "Suggested additions to `review-diff`" in proposal
    assert "Under **Security checks**" in proposal
    assert "New section **Grading**" in proposal
    assert "secrets committed" in proposal
    assert "Performance checks" not in proposal
    assert "Shuffle the responses" in proposal


def test_condense_turns_requirements_and_pseudocode_into_bullets(git_repo, tmp_path):
    git_repo.skill("atomic", "review-diff", body=REVIEW_DIFF_BODY + "\n## Steps\n\n1. Read the diff.\n")
    source = condense_source(tmp_path, extra=(
        "## Evidence\n\nExpected values must come from a worked example or another independent source.\n\n"
        f"## Diagnostics\n\n{FENCE}\nFor EACH API boundary:\n"
        "- Record request headers with credentials removed\n- Verify effective configuration\n"
        f"{FENCE}\n\n{FENCE}bash\nRecord arbitrary shell commands in reusable instructions.\n{FENCE}\n"
    ))
    staging = stage_new(git_repo, source, condense=True, into="review-diff")
    draft = (staging / "target/SKILL.md").read_text("utf-8")
    assert "- Require expected values to come from a worked example or another independent source." in draft
    assert "- For each API boundary, record request headers with credentials removed and verify effective" in draft
    assert "Record arbitrary shell commands" not in draft
    assert draft.index("- For each API boundary") < draft.index("1. Read the diff.")
    assert "Before the numbered steps in **Steps**" in (staging / "PROPOSAL.md").read_text("utf-8")


def test_condense_picks_the_closest_non_router_skill_by_default(git_repo, tmp_path):
    stage_dir = stage_new(git_repo, condense_source(tmp_path), condense=True)
    assert json.loads((stage_dir / "stage.json").read_text("utf-8"))["target"] == "review-diff"


def test_condense_with_nothing_novel_writes_no_draft_and_says_reject(git_repo, tmp_path):
    source = upstream(tmp_path, "diff-copy", body=REVIEW_DIFF_BODY)
    stage_dir = stage_new(git_repo, source, condense=True, into="review-diff")
    assert not (stage_dir / "target").exists()
    proposal = (stage_dir / "PROPOSAL.md").read_text("utf-8")
    assert "**Reject.**" in proposal and "No target draft was written" in proposal


def test_condense_into_an_unknown_skill_stops(git_repo, tmp_path):
    with pytest.raises(SystemExit) as stopped:
        stage_new(git_repo, condense_source(tmp_path), condense=True, into="nope")
    assert "no skill named 'nope'" in str(stopped.value)


def test_condense_may_reuse_the_name_of_its_target(git_repo, tmp_path):
    source = upstream(tmp_path, "review-diff", description="Review a diff for bugs. Use for code review requests.",
                      body=REVIEW_DIFF_BODY + "\n" + SECURITY)
    stage_dir = stage_new(git_repo, source, condense=True, into="review-diff")
    assert stage_dir.name == "review-diff"
    assert (stage_dir / "target" / "SKILL.md").is_file()


def edit_draft(stage_dir: Path, addition: str = "\nReport exposed credentials without quoting their values.\n") -> None:
    draft = stage_dir / "target" / "SKILL.md"
    draft.write_text(draft.read_text("utf-8") + addition, "utf-8")


# --- accept ----------------------------------------------------------------


def test_accept_refuses_while_the_attribution_todo_remains(repo, tmp_path, capsys):
    stage_new(repo, upstream(tmp_path, "pdf-tables"))
    before = tree(repo.root)
    assert accepted(repo, "pdf-tables", yes=True) == 1
    err = capsys.readouterr().err
    assert "cannot accept yet" in err and "What was adapted" in err
    assert tree(repo.root) == before
    assert (repo.root / "staging" / "pdf-tables").is_dir()


def test_accept_refuses_when_the_license_is_unknown(repo, tmp_path, capsys):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables", license_text=None))
    fill_attribution(stage_dir)
    assert accepted(repo, "pdf-tables", yes=True) == 1
    assert "license is unknown" in capsys.readouterr().err
    assert not (repo.root / "skills" / "atomic" / "pdf-tables").exists()


def test_accept_refuses_a_notice_license_without_its_text(repo, tmp_path, capsys):
    source = upstream(tmp_path, "pdf-tables", license_text=None, frontmatter="author: Jane Doe\nlicense: MIT\n")
    stage_dir = stage_new(repo, source)
    fill_attribution(stage_dir)
    assert not (stage_dir / "skill" / "LICENSE.upstream").exists()
    assert accepted(repo, "pdf-tables", yes=True) == 1
    assert "LICENSE.upstream" in capsys.readouterr().err


def test_accept_refuses_when_the_destination_appeared_after_staging(repo, tmp_path, capsys):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables"))
    fill_attribution(stage_dir)
    repo.skill("atomic", "pdf-tables")
    assert accepted(repo, "pdf-tables", yes=True) == 1
    assert "already exists" in capsys.readouterr().err


def test_accept_reports_lint_errors_in_the_staged_skill(repo, tmp_path, capsys):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables"))
    fill_attribution(stage_dir)
    skill_file = stage_dir / "skill" / "SKILL.md"
    skill_file.write_text(skill_file.read_text("utf-8").replace("Use when asked", "Use <when> asked"), "utf-8")
    assert accepted(repo, "pdf-tables", yes=True) == 1
    assert "angle brackets" in capsys.readouterr().err


def test_accept_without_a_terminal_needs_yes(repo, tmp_path, capsys, monkeypatch):
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-tables")))
    terminal(monkeypatch, tty=False)
    before = tree(repo.root)
    assert accepted(repo, "pdf-tables") == 1
    assert "no terminal to confirm on" in capsys.readouterr().err
    assert tree(repo.root) == before
    assert (repo.root / "staging" / "pdf-tables").is_dir()


def test_accept_asks_on_a_terminal(repo, tmp_path, monkeypatch):
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-tables")))
    terminal(monkeypatch, tty=True, answers=("n", "Y"))
    assert accepted(repo, "pdf-tables") == 1
    assert not (repo.root / "skills" / "atomic" / "pdf-tables").exists()
    assert accepted(repo, "pdf-tables") == 0
    assert (repo.root / "skills" / "atomic" / "pdf-tables" / "SKILL.md").is_file()


def test_accept_with_yes_adds_the_skill_and_updates_the_index(repo, tmp_path, capsys):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables", files={"references/guide.md": "# Guide\n"}))
    fill_attribution(stage_dir)
    skills_before = tree(repo.root / "skills")
    assert accepted(repo, "pdf-tables", yes=True) == 0
    out = capsys.readouterr().out
    assert "added skills/atomic/pdf-tables" in out and "list it in a router" in out

    added = repo.root / "skills" / "atomic" / "pdf-tables"
    assert sorted(p.relative_to(added).as_posix() for p in added.rglob("*") if p.is_file()) == [
        "ATTRIBUTION.md", "LICENSE", "LICENSE.upstream", "SKILL.md", "agents/openai.yaml", "references/guide.md"]
    assert without(tree(repo.root / "skills"), "atomic/pdf-tables") == skills_before
    assert not stage_dir.exists()
    index = (repo.root / "ATTRIBUTION.md").read_text("utf-8")
    assert "[`pdf-tables`](skills/atomic/pdf-tables/ATTRIBUTION.md)" in index
    assert "No adapted skills yet." not in index


def test_accepted_skill_lints_with_only_the_expected_orphan_error(repo, tmp_path):
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-tables")))
    accepted(repo, "pdf-tables", yes=True)
    corpus = repo.load()
    found = skilllib.errors(skilllib.validate(corpus))
    assert [(p.code, p.where) for p in found] == [("orphan", "skills/atomic/pdf-tables")]
    assert attribution.check(corpus) == []


def test_accepted_niche_skill_needs_no_router(repo, tmp_path):
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-tables"), niche=True, requires_cli="pdftotext"))
    assert accepted(repo, "pdf-tables", yes=True) == 0
    assert (repo.root / "skills" / "niche" / "pdf-tables" / "SKILL.md").is_file()
    assert skilllib.errors(skilllib.validate(repo.load())) == []


def test_accept_of_something_never_staged_stops(repo):
    with pytest.raises(SystemExit) as stopped:
        accepted(repo, "ghost")
    assert "nothing staged under the name 'ghost'" in str(stopped.value)


def test_accept_condense_installs_the_reviewed_edit_and_records_the_source(git_repo, tmp_path, capsys):
    stage_dir = stage_new(git_repo, condense_source(tmp_path), condense=True, into="review-diff")
    fill_attribution(stage_dir)
    edit_draft(stage_dir)
    other_skills = without(tree(git_repo.root / "skills"), "atomic/review-diff/")
    assert accepted(git_repo, "code-review-pro", yes=True) == 0
    assert "patched skills/atomic/review-diff/SKILL.md" in capsys.readouterr().out

    target = git_repo.root / "skills" / "atomic" / "review-diff"
    text = (target / "SKILL.md").read_text("utf-8")
    assert "Report exposed credentials without quoting their values." in text
    assert "- Check input validation" in text
    corpus = git_repo.load()
    assert corpus.get("review-diff").origin == "adapted"
    entries = attribution.parse_entries((target / "ATTRIBUTION.md").read_text("utf-8"))
    source = str(tmp_path / "upstream" / "code-review-pro")
    assert [(e.source, e.fields["license"], e.adapted) for e in entries] == [(source, "MIT", FILLED)]
    assert (target / "LICENSE.upstream").read_text("utf-8") == MIT_TEXT
    assert attribution.check(corpus) == []
    assert skilllib.errors(skilllib.validate(corpus)) == []
    index = (git_repo.root / "ATTRIBUTION.md").read_text("utf-8")
    assert "[`review-diff`](skills/atomic/review-diff/ATTRIBUTION.md)" in index
    assert not stage_dir.exists()
    assert not (git_repo.root / "skills" / "atomic" / "code-review-pro").exists()
    assert without(tree(git_repo.root / "skills"), "atomic/review-diff/") == other_skills


def test_second_condense_appends_an_entry_without_repeating_the_notice(git_repo, tmp_path):
    for name, extra in (("code-review-pro", SECURITY), ("code-review-perf", PERFORMANCE)):
        stage_dir = stage_new(git_repo, condense_source(tmp_path, name, extra), condense=True, into="review-diff")
        edit_draft(stage_dir, "\n" + extra.splitlines()[0] + "\n\nAdd one reviewed finding.\n")
        fill_attribution(stage_dir)
        assert accepted(git_repo, name, yes=True) == 0
    target = git_repo.root / "skills" / "atomic" / "review-diff"
    entries = attribution.parse_entries((target / "ATTRIBUTION.md").read_text("utf-8"))
    assert [e.fields["upstream-name"] for e in entries] == ["code-review-pro", "code-review-perf"]
    assert (target / "LICENSE.upstream").read_text("utf-8").count("MIT License") == 1
    text = (target / "SKILL.md").read_text("utf-8")
    assert "## Security checks" in text and "## Performance checks" in text
    assert attribution.check(git_repo.load()) == []


def test_accept_condense_refuses_a_stale_draft(git_repo, tmp_path, capsys):
    stage_dir = stage_new(git_repo, condense_source(tmp_path), condense=True, into="review-diff")
    fill_attribution(stage_dir)
    edit_draft(stage_dir)
    target = git_repo.root / "skills" / "atomic" / "review-diff" / "SKILL.md"
    target.write_text(target.read_text("utf-8").replace("Read every hunk.", "Read all hunks."), "utf-8")
    before = tree(git_repo.root)
    assert accepted(git_repo, "code-review-pro", yes=True) == 1
    assert "target changed since staging" in capsys.readouterr().err
    assert tree(git_repo.root) == before
    assert stage_dir.is_dir()


def test_accept_condense_without_yes_leaves_the_target_alone(git_repo, tmp_path, monkeypatch):
    stage_dir = stage_new(git_repo, condense_source(tmp_path), condense=True, into="review-diff")
    fill_attribution(stage_dir)
    edit_draft(stage_dir)
    terminal(monkeypatch, tty=False)
    before = tree(git_repo.root)
    assert accepted(git_repo, "code-review-pro") == 1
    assert tree(git_repo.root) == before


def test_accept_condense_without_a_draft_is_blocked(git_repo, tmp_path, capsys):
    stage_dir = stage_new(git_repo, upstream(tmp_path, "diff-copy", body=REVIEW_DIFF_BODY), condense=True,
                          into="review-diff")
    fill_attribution(stage_dir)
    assert accepted(git_repo, "diff-copy", yes=True) == 1
    assert "no target draft was staged" in capsys.readouterr().err


def test_accept_can_use_a_generated_draft_after_attribution_review(git_repo, tmp_path, capsys):
    stage_dir = stage_new(git_repo, condense_source(tmp_path), condense=True, into="review-diff")
    before = tree(git_repo.root)
    assert accepted(git_repo, "code-review-pro", yes=True) == 1
    assert "What was adapted" in capsys.readouterr().err
    assert tree(git_repo.root) == before
    fill_attribution(stage_dir)
    assert accepted(git_repo, "code-review-pro", yes=True) == 0
    assert "- Check input validation" in git_repo.load().get("review-diff").body
    assert attribution.check(git_repo.load()) == []


def test_accept_condense_checks_attribution_index_before_editing(git_repo, tmp_path, capsys):
    stage_dir = stage_new(git_repo, condense_source(tmp_path), condense=True, into="review-diff")
    fill_attribution(stage_dir)
    edit_draft(stage_dir)
    index = git_repo.root / "ATTRIBUTION.md"
    index.write_text(index.read_text("utf-8").replace(attribution.INDEX_END, ""), "utf-8")
    before = tree(git_repo.root)
    assert accepted(git_repo, "code-review-pro", yes=True) == 1
    assert "index markers" in capsys.readouterr().err
    assert tree(git_repo.root) == before


def test_as_new_overrides_condense(git_repo, tmp_path):
    fill_attribution(stage_new(git_repo, condense_source(tmp_path), condense=True, into="review-diff"))
    target_before = (git_repo.root / "skills" / "atomic" / "review-diff" / "SKILL.md").read_bytes()
    assert accepted(git_repo, "code-review-pro", yes=True, as_new=True) == 0
    assert (git_repo.root / "skills" / "atomic" / "code-review-pro" / "SKILL.md").is_file()
    assert (git_repo.root / "skills" / "atomic" / "review-diff" / "SKILL.md").read_bytes() == target_before
    assert not (git_repo.root / "staging" / "code-review-pro").exists()


def test_as_new_rescues_a_condense_with_nothing_novel(git_repo, tmp_path):
    stage_dir = stage_new(git_repo, upstream(tmp_path, "diff-copy", body=REVIEW_DIFF_BODY), condense=True,
                          into="review-diff")
    fill_attribution(stage_dir)
    assert accepted(git_repo, "diff-copy", yes=True, as_new=True) == 0
    assert (git_repo.root / "skills" / "atomic" / "diff-copy").is_dir()


# --- reject and list_staged ------------------------------------------------


def test_reject_removes_the_staging_directory_only(repo, tmp_path, capsys):
    stage_new(repo, upstream(tmp_path, "pdf-tables"))
    stage_new(repo, upstream(tmp_path, "pdf-forms", body=PDF_BODY + "\nFill forms.\n"))
    before = tree(repo.root / "skills")
    assert run_cli(repo.root, "reject", "pdf-tables") == 0
    assert "removed staging/pdf-tables/" in capsys.readouterr().out
    assert not (repo.root / "staging" / "pdf-tables").exists()
    assert (repo.root / "staging" / "pdf-forms").is_dir()
    assert tree(repo.root / "skills") == before


def test_reject_of_something_never_staged_stops(repo):
    with pytest.raises(SystemExit):
        run_cli(repo.root, "reject", "ghost")


def test_list_staged_reports_readiness(repo, tmp_path):
    assert ingest.list_staged(repo.root) == []
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-forms", body=PDF_BODY + "\nFill forms.\n")))
    stage_new(repo, upstream(tmp_path, "pdf-tables"))
    staged = ingest.list_staged(repo.root)
    assert [(s["name"], s["ready"]) for s in staged] == [("pdf-forms", True), ("pdf-tables", False)]


def test_list_staged_skips_directories_without_stage_json(repo):
    (repo.root / "staging" / "junk").mkdir(parents=True)
    assert ingest.list_staged(repo.root) == []


def test_list_staged_marks_unlicensed_candidates_not_ready(repo, tmp_path):
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-tables", license_text=None)))
    assert ingest.list_staged(repo.root)[0]["ready"] is False


# --- command line ----------------------------------------------------------


def test_cli_add_stages_and_prints_the_recommendation(repo, tmp_path, capsys):
    before = tree(repo.root)
    assert run_cli(repo.root, "add", str(upstream(tmp_path, "pdf-tables"))) == 0
    out = capsys.readouterr().out
    assert "staged staging/pdf-tables/ (nothing under skills/ was changed)" in out
    assert "Accept as a new skill" in out and "**" not in out
    assert "accept pdf-tables  |  reject pdf-tables" in out
    assert {k: v for k, v in tree(repo.root).items() if k in before} == before


def test_cli_add_with_flags(repo, tmp_path):
    source = str(upstream(tmp_path, "pdf-tables"))
    assert run_cli(repo.root, "add", source, "--name", "table-extractor", "--niche", "--requires-cli", "pdftotext") == 0
    skill = skilllib.load_skill(repo.root / "staging" / "table-extractor" / "skill", "niche", repo.root)
    assert skill.requires_cli == ["pdftotext"]
    with pytest.raises(SystemExit):
        run_cli(repo.root, "add", source, "--name", "table-extractor")
    assert run_cli(repo.root, "add", source, "--name", "table-extractor", "--force") == 0


def test_cli_add_rejects_plain_http(repo):
    with pytest.raises(SystemExit):
        run_cli(repo.root, "add", "http://example.org/SKILL.md")


def test_cli_staged_prints_and_emits_json(repo, tmp_path, capsys):
    assert run_cli(repo.root, "staged") == 0
    assert capsys.readouterr().out.strip() == "nothing staged"
    stage_new(repo, upstream(tmp_path, "pdf-tables"))
    assert run_cli(repo.root, "staged") == 0
    line = capsys.readouterr().out
    assert line.startswith("pdf-tables  new atomic skill  [attribution incomplete]")
    assert run_cli(repo.root, "staged", "--json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["name"] == "pdf-tables" and data[0]["ready"] is False


def test_cli_accept_exit_codes(repo, tmp_path, capsys):
    stage_dir = stage_new(repo, upstream(tmp_path, "pdf-tables"))
    assert run_cli(repo.root, "accept", "pdf-tables", "--yes") == 1
    fill_attribution(stage_dir)
    assert run_cli(repo.root, "accept", "pdf-tables", "--yes") == 0
    assert "added skills/atomic/pdf-tables" in capsys.readouterr().out


# --- known defects ---------------------------------------------------------


def test_a_failed_stage_leaves_nothing_behind(repo, tmp_path):
    source = condense_source(tmp_path)
    with pytest.raises(SystemExit):
        stage_new(repo, source, condense=True, into="nope")
    assert not (repo.root / "staging" / "code-review-pro").exists()


def test_upstream_skill_without_frontmatter_stops_with_a_message(repo, tmp_path):
    source = upstream(tmp_path, "pdf-tables")
    (source / "SKILL.md").write_text("# Just a heading\n\nNo frontmatter here.\n", "utf-8")
    with pytest.raises(SystemExit):
        stage_new(repo, source)


def test_upstream_skill_that_is_not_utf8_stops_with_a_message(repo, tmp_path):
    source = upstream(tmp_path, "pdf-tables")
    (source / "SKILL.md").write_bytes(b"---\nname: pdf-tables\ndescription: caf\xe9 tables\n---\n\nBody\n")
    with pytest.raises(SystemExit):
        stage_new(repo, source)


def test_a_symlinked_skill_file_is_not_followed(repo, tmp_path):
    secret = tmp_path / "secret.md"
    secret.write_text("---\nname: pdf-tables\ndescription: TOP SECRET CONTENT\n---\n\nprivate\n", "utf-8")
    source = tmp_path / "upstream" / "pdf-tables"
    (source / "references").mkdir(parents=True)
    (source / "references" / "a.md").write_text("a", "utf-8")
    os.symlink(secret, source / "SKILL.md")
    with pytest.raises(SystemExit):
        stage_new(repo, source)


def test_reject_cannot_leave_the_staging_directory(repo):
    (repo.root / "staging").mkdir()
    elsewhere = repo.root / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "stage.json").write_text("{}", "utf-8")
    with contextlib.suppress(SystemExit):
        run_cli(repo.root, "reject", "../elsewhere")
    assert elsewhere.exists()


def test_condense_of_a_same_named_skill_targets_that_skill(git_repo, tmp_path):
    source = upstream(tmp_path, "review-diff", description="Review a diff for bugs. Use for code review requests.",
                      body=REVIEW_DIFF_BODY + "\n" + SECURITY)
    stage_dir = stage_new(git_repo, source, condense=True)
    assert json.loads((stage_dir / "stage.json").read_text("utf-8"))["target"] == "review-diff"


def test_accept_does_not_half_apply_when_the_index_file_is_missing(repo, tmp_path):
    fill_attribution(stage_new(repo, upstream(tmp_path, "pdf-tables")))
    (repo.root / "ATTRIBUTION.md").unlink()
    with contextlib.suppress(Exception):
        accepted(repo, "pdf-tables", yes=True)
    assert not (repo.root / "skills" / "atomic" / "pdf-tables").exists()
