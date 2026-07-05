"""Tests for lexical retrieval."""

from __future__ import annotations

from go_contributor.retrieval.lexical import extract_keywords


def test_extract_keywords_backtick():
    keywords = extract_keywords(
        issue_title="Bug in `ParseFlags` function",
        issue_body="The `ParseFlags` function panics when `args` is nil",
        issue_comments=[],
    )
    assert "ParseFlags" in keywords


def test_extract_keywords_camel_case():
    keywords = extract_keywords(
        issue_title="AddCommand does not set parent",
        issue_body="When calling AddCommand the Parent field is nil",
        issue_comments=[],
    )
    assert any("AddCommand" in k or "AddCommand" == k for k in keywords)


def test_extract_keywords_deduplication():
    keywords = extract_keywords(
        issue_title="`Foo` `Foo` `Foo`",
        issue_body="",
        issue_comments=[],
    )
    assert keywords.count("Foo") == 1


def test_extract_keywords_empty():
    keywords = extract_keywords("", "", [])
    assert isinstance(keywords, list)
