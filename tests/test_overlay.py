"""Overlay checkouts: a second skills/ tree layered on the root, such as a private repository."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import pytest

import attribution
import compose_addenda
import eval_cases
import eval_triggers
import skilllib
from conftest import CorpusBuilder
from test_attribution import MIT_TEXT, adapted_skill, with_index


def error_codes(corpus: skilllib.Corpus) -> set[str]:
    return {p.code for p in skilllib.errors(skilllib.validate(corpus))}


@pytest.fixture
def overlay(tmp_path: Path) -> CorpusBuilder:
    root = tmp_path / "private"
    root.mkdir()
    return CorpusBuilder(root)


def test_overlay_skills_join_the_corpus_and_pass_the_lint(small_corpus, overlay):
    overlay.skill("niche", "acme-cli", metadata={"requires-cli": "acme"},
                  description="Operate the acme CLI for deploys and logs. Use for any acme command.")
    corpus = skilllib.load_corpus(small_corpus.root, [overlay.root])
    skill = corpus.get("acme-cli")
    assert skill is not None and skill.is_niche
    assert skill.rel == "private:skills/niche/acme-cli"
    assert not corpus.in_root(skill) and corpus.in_root(corpus.get("review"))
    assert skilllib.errors(skilllib.validate(corpus)) == []


def test_overlay_name_clash_fails_the_lint(small_corpus, overlay):
    overlay.skill("niche", "wrangler", metadata={"requires-cli": "wrangler"})
    codes = error_codes(skilllib.load_corpus(small_corpus.root, [overlay.root]))
    assert "duplicate-name" in codes


def test_overlay_routers_count_toward_the_router_limit(small_corpus, overlay):
    for index in range(5):
        overlay.skill("routers", f"extra-{index}", metadata={"routes": "review-diff"})
    codes = error_codes(skilllib.load_corpus(small_corpus.root, [overlay.root]))
    assert "too-many-routers" in codes


def test_overlay_without_skills_dir_is_a_layout_error(small_corpus, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    problems = skilllib.load_corpus(small_corpus.root, [empty]).problems
    assert any(p.code == "layout" and "overlay" in p.message for p in problems)


def test_overlay_changes_the_fingerprint(small_corpus, overlay):
    before = skilllib.fingerprint(small_corpus.root)
    overlay.skill("niche", "acme-cli", metadata={"requires-cli": "acme"})
    assert skilllib.fingerprint(small_corpus.root, [overlay.root]) != before
    assert skilllib.fingerprint(small_corpus.root) == before


def test_overlay_evals_are_loaded_with_a_labelled_source(small_corpus, overlay):
    overlay.write("evals/triggers/private.jsonl", json.dumps({"prompt": "deploy with acme", "skill": "acme-cli",
                                                             "niche": True}) + "\n")
    overlay.write("evals/cases/acme.toml", 'id = "acme"\nprompt = "deploy with acme"\n')
    cases, problems = eval_triggers.load_trigger_cases(small_corpus.root, [overlay.root])
    assert problems == []
    assert [c.source for c in cases] == ["private:evals/triggers/private.jsonl:1"]
    _, case_problems = eval_cases.load_cases(small_corpus.root, [overlay.root])
    assert all(p.where.startswith("private:") for p in case_problems)


def test_attribution_index_leaves_overlay_skills_out(builder, overlay):
    with_index(builder)
    adapted_skill(builder, "checklist")
    adapted_skill(overlay, "secret-checklist", notice=MIT_TEXT, sync=False)
    corpus = skilllib.load_corpus(builder.root, [overlay.root])
    index = attribution.render_index(corpus)
    assert "checklist" in index and "secret-checklist" not in index


def test_compose_places_overlay_skills_and_keeps_executable_bits(small_corpus, overlay, tmp_path):
    skill_dir = overlay.skill("niche", "acme-cli", metadata={"requires-cli": "acme"})
    script = skill_dir / "scripts" / "run"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\necho ok\n", "utf-8")
    script.chmod(0o755)
    (skill_dir / "scripts" / "data.txt").write_text("plain\n", "utf-8")
    corpus = skilllib.load_corpus(small_corpus.root, [overlay.root])
    out = tmp_path / "out"
    compose_addenda.compose(corpus, corpus.config.harnesses["claude-code"], out, {"acme-cli"})
    assert os.access(out / "acme-cli" / "scripts" / "run", os.X_OK)
    assert not os.access(out / "acme-cli" / "scripts" / "data.txt", os.X_OK)
    manifest = json.loads((out / compose_addenda.MANIFEST).read_text("utf-8"))
    assert "acme-cli" in manifest["skills"]
    assert manifest["fingerprint"] == skilllib.fingerprint(small_corpus.root, [overlay.root])


def test_overlay_comes_from_the_flag_or_the_environment(monkeypatch, tmp_path):
    parser = argparse.ArgumentParser()
    skilllib.add_root_argument(parser)
    monkeypatch.setenv(skilllib.OVERLAY_ENV, os.pathsep.join(["/a", "/b"]))
    assert skilllib.overlays_from(parser.parse_args([])) == [Path("/a"), Path("/b")]
    assert skilllib.overlays_from(parser.parse_args(["--overlay", "/c"])) == [Path("/c")]
    monkeypatch.setenv(skilllib.OVERLAY_ENV, "")
    assert skilllib.overlays_from(parser.parse_args([])) == []
