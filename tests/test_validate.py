"""Corpus loading, validation rules, and addendum composition."""

from __future__ import annotations

import pytest

import skilllib
from skilllib import Problem

CLAUDE_ONLY = ["Use $ARGUMENTS here.", "Read " + "$" + "{CLAUDE_SKILL_DIR}/notes.md."]


def check(builder) -> list[Problem]:
    return skilllib.validate(builder.load())


def find(problems: list[Problem], code: str, level: str = "error", where: str | None = None) -> list[Problem]:
    return [p for p in problems if p.code == code and p.level == level and (where is None or p.where == where)]


def hub(builder, *routes: str, name: str = "hub") -> None:
    """A router that routes to and names each target."""
    builder.skill("routers", name, metadata={"routes": ", ".join(routes)})


def worker(builder, name: str = "worker", **kwargs):
    """An atomic skill with a router in front of it."""
    hub(builder, name)
    return builder.skill("atomic", name, **kwargs)


def raw_skill(frontmatter: dict, body: str = "Do the work.\n") -> str:
    return skilllib.render_skill(frontmatter, body)


VALID_FRONTMATTER = {
    "name": "worker",
    "description": "Do the worker job thoroughly. Use when someone asks for worker.",
    "disable-model-invocation": True,
    "metadata": {"origin": "original"},
}


# --- a valid corpus --------------------------------------------------------


def test_valid_corpus_has_no_problems(small_corpus):
    corpus = small_corpus.load()
    assert corpus.problems == []
    assert skilllib.validate(corpus) == []


def test_load_discovers_every_tier(small_corpus):
    corpus = small_corpus.load()
    assert {s.name for s in corpus.by_tier("routers")} == {"review", "write"}
    assert len(corpus.by_tier("atomic")) == 4
    assert [s.name for s in corpus.by_tier("niche")] == ["wrangler"]
    assert "wrangler" not in {s.name for s in corpus.general}
    assert corpus.routers_of("review-diff") == ["review"]


# --- frontmatter and identity ----------------------------------------------


def test_malformed_frontmatter_is_reported_at_load_time(builder):
    worker(builder, raw="no fence at all\n")
    corpus = builder.load()
    assert corpus.get("worker") is None
    assert find(skilllib.validate(corpus), "frontmatter", where="skills/atomic/worker")


def test_frontmatter_problem_carries_the_line_number(builder):
    worker(builder, raw="---\nname: worker\nname: again\n---\nBody\n")
    [problem] = find(check(builder), "frontmatter")
    assert "line 3" in problem.message


def test_directory_without_skill_file_is_a_layout_error(builder):
    (builder.root / "skills" / "atomic" / "empty").mkdir()
    assert find(check(builder), "layout", where="skills/atomic/empty")


def test_missing_skills_directory_is_a_layout_error(tmp_path):
    corpus = skilllib.load_corpus(tmp_path)
    assert find(skilllib.validate(corpus), "layout", where="skills")


def test_name_must_equal_directory_name(builder):
    worker(builder, frontmatter={"name": "other"})
    [problem] = find(check(builder), "name")
    assert "directory name" in problem.message


@pytest.mark.parametrize("name", ["Bad_Name", "double--hyphen", "-leading", "x" * 65])
def test_name_charset_and_length(builder, name):
    worker(builder, name)
    assert find(check(builder), "name", where=f"skills/atomic/{name}")


def test_name_is_required(builder):
    fm = {k: v for k, v in VALID_FRONTMATTER.items() if k != "name"}
    worker(builder, raw=raw_skill(fm))
    assert find(check(builder), "name")


def test_duplicate_name_across_tiers(builder):
    worker(builder)
    builder.skill("niche", "worker")
    [problem] = find(check(builder), "duplicate-name")
    assert "worker" in problem.message


# --- description -----------------------------------------------------------


def test_description_is_required(builder):
    fm = {k: v for k, v in VALID_FRONTMATTER.items() if k != "description"}
    worker(builder, raw=raw_skill(fm))
    assert find(check(builder), "description")


def test_description_over_the_limit(builder):
    worker(builder, description=("word " * 250).strip())
    [problem] = find(check(builder), "description")
    assert "limit is 1024" in problem.message


def test_short_description_is_a_warning_not_an_error(builder):
    worker(builder, description="Too short.")
    problems = check(builder)
    assert find(problems, "description", level="warning")
    assert skilllib.errors(problems) == []


def test_description_with_angle_brackets(builder):
    worker(builder, description="Run <fast> checks on the repository. Use when asked to verify.")
    [problem] = find(check(builder), "description")
    assert "angle brackets" in problem.message


def test_multiline_description(builder):
    raw = (
        "---\nname: worker\ndescription: |\n  First line of the description\n  and a second line.\n"
        "disable-model-invocation: true\nmetadata:\n  origin: original\n---\n\nDo the work.\n"
    )
    worker(builder, raw=raw)
    assert any("single line" in p.message for p in find(check(builder), "description"))


# --- frontmatter keys and metadata -----------------------------------------


def test_unknown_top_level_key(builder):
    worker(builder, frontmatter={"owner": "me"})
    [problem] = find(check(builder), "unknown-key")
    assert "owner" in problem.message


def test_harness_keys_are_allowed(builder):
    worker(builder, frontmatter={"argument-hint": "[topic]", "license": "MIT"})
    assert skilllib.errors(check(builder)) == []


def test_non_string_metadata_value(builder):
    worker(builder, metadata={"flag": True})
    [problem] = find(check(builder), "metadata")
    assert "metadata.flag" in problem.message


def test_metadata_must_be_a_mapping(builder):
    worker(builder, frontmatter={"metadata": "text"})
    assert any("mapping" in p.message for p in find(check(builder), "metadata"))


def test_origin_is_required(builder):
    fm = {k: v for k, v in VALID_FRONTMATTER.items() if k != "metadata"}
    worker(builder, raw=raw_skill(fm))
    assert find(check(builder), "origin")


def test_origin_must_be_known(builder):
    worker(builder, metadata={"origin": "invented"})
    assert find(check(builder), "origin")


def test_adapted_origin_is_accepted(builder):
    worker(builder, metadata={"origin": "adapted"})
    assert find(check(builder), "origin") == []


# --- body ------------------------------------------------------------------


def test_empty_body(builder):
    worker(builder, body="  ")
    assert find(check(builder), "body")


def test_overlong_body_is_a_warning(builder):
    worker(builder, body="line\n" * 450)
    problems = check(builder)
    assert find(problems, "body", level="warning")
    assert skilllib.errors(problems) == []


@pytest.mark.parametrize("text", CLAUDE_ONLY)
def test_claude_only_placeholder_in_base_body(builder, text):
    worker(builder, body=text)
    assert find(check(builder), "harness-lock-in")


def test_claude_only_placeholder_is_fine_in_an_addendum(builder):
    worker(builder, body="Take the invocation argument.", addenda={"claude-code": "Use $ARGUMENTS."})
    assert find(check(builder), "harness-lock-in") == []


@pytest.mark.parametrize("stem", ["claude", "agents", "gemini"])
def test_addendum_named_like_a_memory_file_is_rejected(builder, stem):
    worker(builder, addenda={stem: "Harness note."})
    found = find(check(builder), "addendum")
    assert found and "memory file" in found[0].message


def test_link_to_a_missing_file(builder):
    worker(builder, body="See [notes](references/notes.md).")
    [problem] = find(check(builder), "link")
    assert "does not exist" in problem.message


def test_link_to_an_existing_file(builder):
    directory = worker(builder, body="See [notes](references/notes.md#top).")
    (directory / "references").mkdir()
    (directory / "references" / "notes.md").write_text("Notes.\n", "utf-8")
    assert find(check(builder), "link") == []


def test_link_escaping_the_skill_directory(builder):
    builder.skill("atomic", "other")
    worker(builder, body="See [other](../other/SKILL.md).")
    [problem] = find(check(builder), "link")
    assert "leaves the skill directory" in problem.message


def test_external_and_anchor_links_are_ignored(builder):
    worker(builder, body="See [docs](https://example.com/x) and [top](#top) and [mail](mailto:a@b.c).")
    assert find(check(builder), "link") == []


def test_links_inside_code_are_ignored(builder):
    fence = chr(96) * 3
    tick = chr(96)
    body = f"{fence}md\n[x](missing.md)\n{fence}\n\nInline {tick}[y](gone.md){tick} too.\n"
    worker(builder, body=body)
    assert find(check(builder), "link") == []


# --- routers ---------------------------------------------------------------


def test_too_many_routers(builder):
    builder.skill("atomic", "worker")
    for number in range(7):
        hub(builder, "worker", name=f"hub-{number}")
    [problem] = find(check(builder), "too-many-routers")
    assert "7 routers" in problem.message


def test_six_routers_are_allowed(builder):
    builder.skill("atomic", "worker")
    for number in range(6):
        hub(builder, "worker", name=f"hub-{number}")
    assert find(check(builder), "too-many-routers") == []


def test_router_without_routes(builder):
    builder.skill("routers", "bare")
    [problem] = find(check(builder), "routes")
    assert "metadata.routes" in problem.message


def test_route_to_a_missing_skill(builder):
    hub(builder, "ghost")
    [problem] = find(check(builder), "routes")
    assert "does not exist" in problem.message


def test_route_to_a_niche_skill(builder):
    builder.skill("niche", "tool")
    hub(builder, "tool")
    [problem] = find(check(builder), "routes")
    assert "niche/" in problem.message


def test_route_declared_but_not_named_in_the_body(builder):
    builder.skill("atomic", "worker")
    builder.skill("routers", "hub", metadata={"routes": "worker"}, body="Pick whichever fits.")
    [problem] = find(check(builder), "routes")
    assert "never named" in problem.message


def test_router_carrying_a_hide_flag(builder):
    builder.skill("atomic", "worker")
    builder.skill("routers", "hub", metadata={"routes": "worker"}, hidden=True)
    assert find(check(builder), "router-hidden", where="skills/routers/hub")


def test_only_routers_may_declare_routes(builder):
    worker(builder, metadata={"routes": "other"})
    assert any("only routers" in p.message for p in find(check(builder), "routes"))


# --- hiding ----------------------------------------------------------------


def test_atomic_without_disable_model_invocation(builder):
    worker(builder, hidden=False)
    problems = find(check(builder), "not-hidden")
    assert any("disable-model-invocation" in p.message for p in problems)


def test_atomic_without_openai_yaml(builder):
    directory = worker(builder)
    (directory / "agents" / "openai.yaml").unlink()
    [problem] = find(check(builder), "not-hidden")
    assert "openai.yaml" in problem.message


def test_openai_yaml_that_does_not_disable_implicit_invocation(builder):
    directory = worker(builder)
    (directory / "agents" / "openai.yaml").write_text("policy:\n  allow_implicit_invocation: true\n", "utf-8")
    assert find(check(builder), "not-hidden")


def test_niche_without_disable_model_invocation(builder):
    builder.skill("niche", "tool", hidden=False)
    assert find(check(builder), "not-hidden")


# --- tiers -----------------------------------------------------------------


def test_orphan_atomic_skill(builder):
    hub(builder, "worker")
    builder.skill("atomic", "worker")
    builder.skill("atomic", "lonely")
    [problem] = find(check(builder), "orphan")
    assert problem.where == "skills/atomic/lonely"


def test_niche_skill_is_never_an_orphan(builder):
    builder.skill("niche", "tool")
    assert check(builder) == []


def test_niche_without_requires_cli(builder):
    builder.skill("niche", "tool", metadata={"requires-cli": ""})
    assert find(check(builder), "requires-cli", where="skills/niche/tool")


@pytest.mark.parametrize("name", ["aws-s3", "cloudflare-kv", "wrangler", "terraform-plan"])
def test_niche_leak_by_name_pattern(builder, name):
    worker(builder, name)
    [problem] = find(check(builder), "niche-leak")
    assert "skills/niche/" in problem.message


def test_niche_leak_by_requires_cli(builder):
    worker(builder, metadata={"requires-cli": "jq"})
    [problem] = find(check(builder), "niche-leak")
    assert "requires-cli" in problem.message


def test_niche_name_pattern_is_fine_inside_niche(builder):
    builder.skill("niche", "aws-s3")
    assert check(builder) == []


def test_stray_skill_file(builder):
    worker(builder)
    builder.write("skills/atomic/worker/nested/SKILL.md", "---\nname: nested\n---\n")
    [problem] = find(check(builder), "layout")
    assert problem.where == "skills/atomic/worker/nested/SKILL.md"


def test_stray_skill_file_at_the_wrong_depth(builder):
    builder.write("skills/atomic/a/b/SKILL.md", "---\nname: b\n---\n")
    assert find(check(builder), "layout", where="skills/atomic/a/b/SKILL.md")


# --- addenda ---------------------------------------------------------------


def test_addendum_for_an_unknown_harness(builder):
    worker(builder, addenda={"nonesuch": "Some text."})
    [problem] = find(check(builder), "addendum")
    assert "unknown harness 'nonesuch'" in problem.message
    assert problem.where == "skills/atomic/worker/addenda/nonesuch.md"


def test_empty_addendum(builder):
    worker(builder, addenda={"codex": "  \n"})
    [problem] = find(check(builder), "addendum")
    assert "empty" in problem.message


def test_valid_addendum_passes(builder):
    worker(builder, addenda={"codex": "Some text."})
    assert check(builder) == []


def test_addendum_with_a_bad_position_is_a_frontmatter_problem(builder):
    worker(builder, addenda={"codex": "---\nposition: middle\n---\nText."})
    assert find(check(builder), "frontmatter", where="skills/atomic/worker")


def test_shared_addendum_under_an_unknown_tier(builder):
    builder.shared_addendum("bogus", "codex", "Text.")
    [problem] = find(check(builder), "addendum")
    assert "unknown tier 'bogus'" in problem.message


def test_shared_addendum_for_an_unknown_harness(builder):
    builder.shared_addendum("atomic", "nonesuch", "Text.")
    assert find(check(builder), "addendum", where="skills/_shared/addenda/atomic/nonesuch.md")


def test_shared_addendum_for_a_known_harness_passes(builder):
    builder.shared_addendum("routers", "codex", "Use $name to invoke a skill.")
    assert check(builder) == []


# --- compose_body ----------------------------------------------------------

OWN_SOURCE = "skills/atomic/worker/addenda/codex.md"
SHARED_SOURCE = "skills/_shared/addenda/atomic/codex.md"


def compose(builder, harness):
    corpus = builder.load()
    return skilllib.compose_body(corpus, corpus.get("worker"), harness)


def test_addendum_is_appended_by_default(builder):
    worker(builder, body="Base text.", addenda={"codex": "Codex note."})
    assert compose(builder, "codex") == f"Base text.\n\n<!-- addendum: {OWN_SOURCE} -->\nCodex note.\n"


def test_prepend_position_puts_the_addendum_first(builder):
    worker(builder, body="Base text.", addenda={"codex": "---\nposition: prepend\n---\nFirst."})
    assert compose(builder, "codex") == f"<!-- addendum: {OWN_SOURCE} -->\nFirst.\n\nBase text.\n"


def test_shared_tier_addendum_comes_before_the_skills_own(builder):
    worker(builder, body="Base text.", addenda={"codex": "Own note."})
    builder.shared_addendum("atomic", "codex", "Shared note.")
    assert compose(builder, "codex") == (
        "Base text.\n\n"
        f"<!-- addendum: {SHARED_SOURCE} -->\nShared note.\n\n"
        f"<!-- addendum: {OWN_SOURCE} -->\nOwn note.\n"
    )


def test_shared_and_own_addenda_each_honour_their_position(builder):
    worker(builder, body="Base text.", addenda={"codex": "Own note."})
    builder.shared_addendum("atomic", "codex", "---\nposition: prepend\n---\nShared note.")
    assert compose(builder, "codex") == (
        f"<!-- addendum: {SHARED_SOURCE} -->\nShared note.\n\n"
        "Base text.\n\n"
        f"<!-- addendum: {OWN_SOURCE} -->\nOwn note.\n"
    )


def test_harness_none_returns_the_base_body(builder):
    worker(builder, body="Base text.", addenda={"codex": "Codex note."})
    builder.shared_addendum("atomic", "codex", "Shared note.")
    assert compose(builder, None) == "Base text.\n"


def test_harness_without_addenda_returns_the_base_body(builder):
    worker(builder, body="Base text.", addenda={"codex": "Codex note."})
    assert compose(builder, "pi") == "Base text.\n"


def test_addenda_for_orders_tier_wide_before_own(builder):
    worker(builder, addenda={"codex": "Own note."})
    builder.shared_addendum("atomic", "codex", "Shared note.")
    corpus = builder.load()
    found = skilllib.addenda_for(corpus, corpus.get("worker"), "codex")
    assert [a.text for a in found] == ["Shared note.", "Own note."]


def test_invocation_accepts_only_explicit(builder):
    builder.skill("niche", "loader", metadata={"requires-cli": "loader", "invocation": "sometimes"})
    assert find(check(builder), "metadata", where="skills/niche/loader")


def test_explicit_invocation_does_not_apply_to_a_router(builder):
    builder.skill("routers", "hub", metadata={"routes": "", "invocation": "explicit"})
    assert any("router" in p.message for p in find(check(builder), "metadata", where="skills/routers/hub"))


def test_explicit_niche_skill_passes(builder):
    builder.skill("niche", "loader", metadata={"requires-cli": "loader", "invocation": "explicit"})
    assert find(check(builder), "metadata") == []
