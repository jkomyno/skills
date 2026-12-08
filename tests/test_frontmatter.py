"""Frontmatter parsing, dumping, and rendering."""

from __future__ import annotations

import pytest

from skilllib import FrontmatterError, dump_frontmatter, parse_frontmatter, render_skill, split_frontmatter


def fail(raw: str, **kwargs) -> FrontmatterError:
    with pytest.raises(FrontmatterError) as info:
        parse_frontmatter(raw, **kwargs)
    return info.value


# --- split_frontmatter -----------------------------------------------------


def test_split_returns_raw_block_and_body():
    assert split_frontmatter("---\na: b\n---\n\n# Title\n") == ("a: b", "# Title\n")


def test_split_without_opening_fence_fails_on_line_one():
    with pytest.raises(FrontmatterError, match="must start with") as info:
        split_frontmatter("# Title\n")
    assert info.value.line == 1


def test_split_unclosed_fence_fails():
    with pytest.raises(FrontmatterError, match="never closed"):
        split_frontmatter("---\na: b\n\n# Title\n")


def test_split_strips_bom_and_crlf():
    text = "\ufeff---\r\na: b\r\n---\r\n\r\nBody\r\n"
    assert split_frontmatter(text) == ("a: b", "Body\n")


def test_split_tolerates_trailing_spaces_on_fences():
    assert split_frontmatter("---  \na: b\n---  \nBody") == ("a: b", "Body")


def test_split_empty_document_fails():
    with pytest.raises(FrontmatterError):
        split_frontmatter("")


# --- scalars ---------------------------------------------------------------


def test_plain_scalars_stay_strings():
    assert parse_frontmatter("name: review-diff\ncount: 12") == {"name": "review-diff", "count": "12"}


def test_double_quoted_scalar_decodes_escapes():
    assert parse_frontmatter(r'a: "x\ny \"q\" \u00e9"') == {"a": 'x\ny "q" \u00e9'}


def test_single_quoted_scalar_unescapes_doubled_quote():
    assert parse_frontmatter("a: 'it''s: fine'") == {"a": "it's: fine"}


def test_quoted_scalars_may_contain_colon_and_hash():
    assert parse_frontmatter('a: "x: y # z"\nb: \'x: y # z\'') == {"a": "x: y # z", "b": "x: y # z"}


@pytest.mark.parametrize(
    ("raw", "value"),
    [("true", True), ("false", False), ("True", True), ("FALSE", False), ("null", None), ("~", None)],
)
def test_booleans_and_null(raw, value):
    assert parse_frontmatter(f"a: {raw}") == {"a": value}


def test_quoted_boolean_stays_a_string():
    assert parse_frontmatter('a: "true"') == {"a": "true"}


def test_empty_value_is_none():
    assert parse_frontmatter("a:\nb: 1") == {"a": None, "b": "1"}


def test_empty_input_is_empty_mapping():
    assert parse_frontmatter("") == {}


def test_unterminated_double_quote_fails():
    assert "unterminated double-quoted" in str(fail('a: "x'))


def test_unterminated_single_quote_fails():
    assert "unterminated single-quoted" in str(fail("a: 'x"))


def test_unescaped_quote_inside_single_quotes_fails():
    assert "unescaped quote" in str(fail("a: 'x'y'"))


def test_bad_double_quoted_escape_fails():
    assert "bad double-quoted" in str(fail(r'a: "x\q"'))


# --- lists -----------------------------------------------------------------


def test_inline_list_with_quoted_commas():
    assert parse_frontmatter("a: [x, \"y, z\", 'w']") == {"a": ["x", "y, z", "w"]}


def test_empty_inline_list():
    assert parse_frontmatter("a: []") == {"a": []}


def test_unterminated_inline_list_fails():
    assert "unterminated inline list" in str(fail("a: [x, y"))


def test_block_list():
    assert parse_frontmatter("a:\n  - x\n  - 'y z'\n  - true\nb: 1") == {"a": ["x", "y z", True], "b": "1"}


def test_block_list_rejects_a_non_list_line():
    error = fail("a:\n  - x\n  y: z")
    assert error.line == 4
    assert "scalar items" in str(error)


# --- mappings, block scalars, continuation ---------------------------------


def test_nested_mapping():
    raw = "name: x\nmetadata:\n  origin: original\n  tags: a, b\nlicense: MIT"
    assert parse_frontmatter(raw) == {
        "name": "x",
        "metadata": {"origin": "original", "tags": "a, b"},
        "license": "MIT",
    }


def test_literal_block_scalar_keeps_line_breaks():
    assert parse_frontmatter("d: |\n  one\n  two\n\n  three\nx: 1") == {"d": "one\ntwo\n\nthree", "x": "1"}


def test_folded_block_scalar_joins_lines_within_a_paragraph():
    assert parse_frontmatter("d: >\n  one\n  two\n\n  three\nx: 1") == {"d": "one two\nthree", "x": "1"}


def test_block_scalar_header_with_chomping_indicator():
    assert parse_frontmatter("d: |-\n  one\nx: 1") == {"d": "one", "x": "1"}


def test_unsupported_block_scalar_header_fails():
    assert "block scalar header" in str(fail("d: |2\n  one"))


def test_indented_continuation_lines_join_with_spaces():
    assert parse_frontmatter("d: one\n  two\n  three\nx: 1") == {"d": "one two three", "x": "1"}


def test_comments_and_blank_lines_are_ignored():
    raw = "# leading\n\nname: x\n# between\n\nmetadata:\n  # nested\n  origin: original\n"
    assert parse_frontmatter(raw) == {"name": "x", "metadata": {"origin": "original"}}


def test_duplicate_key_fails_with_its_line():
    error = fail("name: a\nname: b")
    assert "duplicate key 'name'" in str(error)
    assert error.line == 3


def test_duplicate_nested_key_fails_with_its_line():
    error = fail("name: x\nmetadata:\n  origin: a\n  origin: b")
    assert error.line == 5


def test_tab_indentation_fails():
    error = fail("metadata:\n\torigin: a")
    assert "tabs" in str(error)
    assert error.line == 3


def test_leading_tab_on_top_level_key_fails():
    assert "tabs" in str(fail("\tname: a"))


def test_unexpected_indentation_fails():
    assert "unexpected indentation" in str(fail(" a: b"))


def test_line_without_a_key_fails():
    error = fail("name: a\nnot a key")
    assert error.line == 3
    assert "expected 'key: value'" in str(error)


def test_inline_mapping_is_rejected_when_strict_and_kept_as_text_otherwise():
    assert "inline mappings" in str(fail("a: {x: 1}"))
    assert parse_frontmatter("a: {x: 1}", strict=False) == {"a": "{x: 1}"}


# --- strict mode -----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ("description: Use when: asked", "': '"),
        ("description: ends with colon:", "': '"),
        ("description: a # comment", "' #'"),
        ("description: *anchor", "indicator '*'"),
        ("description: &anchor", "indicator '&'"),
        ("description: !tag", "indicator '!'"),
        ("description: %directive", "indicator '%'"),
        ("description: @mention", "indicator '@'"),
    ],
)
def test_strict_rejects_ambiguous_plain_scalars(raw, fragment):
    error = fail(raw)
    assert fragment in str(error)
    assert "double quotes" in str(error)


def test_strict_rejects_leading_backtick():
    assert "indicator" in str(fail("description: " + chr(96) + "code" + chr(96)))


@pytest.mark.parametrize(
    "raw",
    ["description: Use when: asked", "description: a # comment", "description: *anchor", "description: @mention"],
)
def test_non_strict_accepts_them_verbatim(raw):
    key, _, value = raw.partition(": ")
    assert parse_frontmatter(raw, strict=False) == {key: value}


def test_strict_applies_inside_lists_and_nested_mappings():
    assert fail("a: [x, y: z]").line == 2
    assert fail("metadata:\n  tags: a: b").line == 3


def test_hash_without_a_leading_space_is_not_a_comment():
    assert parse_frontmatter("a: issue#12") == {"a": "issue#12"}


def test_errors_carry_the_line_number_in_the_message():
    error = fail("name: ok\ndescription: bad: value")
    assert error.line == 3
    assert str(error).startswith("line 3: ")


def test_errors_without_a_line_have_a_plain_message():
    assert str(FrontmatterError("boom")) == "boom"


# --- dump and render -------------------------------------------------------


def test_dump_uses_canonical_key_order():
    data = {
        "z-custom": "1",
        "metadata": {"origin": "original"},
        "disable-model-invocation": True,
        "argument-hint": "[topic]",
        "allowed-tools": "Read",
        "compatibility": "any",
        "license": "MIT",
        "description": "d",
        "name": "n",
        "a-custom": "x",
    }
    keys = [line.split(":")[0] for line in dump_frontmatter(data).splitlines() if not line.startswith(" ")]
    assert keys == [
        "name", "description", "license", "compatibility", "allowed-tools",
        "argument-hint", "disable-model-invocation", "metadata", "a-custom", "z-custom",
    ]


def test_dump_nested_mapping_is_indented_and_lists_are_inline():
    text = dump_frontmatter({"name": "n", "metadata": {"origin": "original"}, "tags": ["a", "b c"]})
    assert text == "name: n\nmetadata:\n  origin: original\ntags: [a, b c]"


def test_dump_quotes_only_when_needed():
    assert dump_frontmatter({"a": "plain words", "b": "x: y", "c": True, "d": False}) == (
        'a: plain words\nb: "x: y"\nc: true\nd: false'
    )


ROUND_TRIP_VALUES = [
    "plain words",
    "has: colon",
    "ends with colon:",
    "has # hash",
    " leading space",
    "trailing space ",
    "true",
    "False",
    "null",
    "123",
    "1.5",
    "caf\u00e9 \u2192 ok",
    'say "hi"',
    "back\\slash",
    "tab\there",
    "new\nline",
    "'single'",
    "-dash",
    "*star",
    "",
]


@pytest.mark.parametrize("value", ROUND_TRIP_VALUES)
def test_scalar_round_trip(value):
    assert parse_frontmatter(dump_frontmatter({"key": value})) == {"key": value}


def test_unicode_is_written_unescaped():
    assert dump_frontmatter({"k": "caf\u00e9"}) == 'k: "caf\u00e9"'


def test_whole_document_round_trip():
    data = {
        "name": "review-diff",
        "description": 'Review a diff. Use for "check my PR": quick, careful # passes.',
        "disable-model-invocation": True,
        "metadata": {"origin": "adapted", "tags": "review, diff"},
    }
    assert parse_frontmatter(dump_frontmatter(data)) == data


def test_list_round_trip():
    assert parse_frontmatter(dump_frontmatter({"tags": ["a", "b c", "d: e"]})) == {"tags": ["a", "b c", "d: e"]}


def test_list_item_with_comma_round_trips():
    assert parse_frontmatter(dump_frontmatter({"tags": ["a, b", "c"]})) == {"tags": ["a, b", "c"]}


def test_value_with_trailing_newline_round_trips():
    assert parse_frontmatter(dump_frontmatter({"k": "abc\n"})) == {"k": "abc\n"}


def test_render_skill_wraps_frontmatter_and_normalises_body():
    text = render_skill({"name": "n", "description": "d"}, "\n\n# Title\n\nText\n\n\n")
    assert text == "---\nname: n\ndescription: d\n---\n\n# Title\n\nText\n"


def test_render_then_split_and_parse():
    frontmatter = {"name": "n", "description": "Say: hello", "metadata": {"origin": "original"}}
    raw, body = split_frontmatter(render_skill(frontmatter, "Body line"))
    assert parse_frontmatter(raw) == frontmatter
    assert body == "Body line\n"

