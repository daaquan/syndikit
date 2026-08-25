"""Tolerant recovery: feeds that are not well-formed XML but are still feeds."""

import pytest

import syndikit
from syndikit.loose import build_loose

RAW_AMPERSAND = """<rss version="2.0"><channel>
  <title>T & U</title>
  <item><title>a & b</title><link>https://example.com/1</link>
    <pubDate>Mon, 24 Aug 2026 10:00:00 +0900</pubDate></item>
  <item><title>c</title><link>https://example.com/2</link>
    <pubDate>Mon, 24 Aug 2026 11:00:00 +0900</pubDate></item>
</channel></rss>"""

MISMATCHED = """<rss version="2.0"><channel><title>T</title>
  <item><title>one</title><link>https://example.com/1</link></i>
  <item><title>two</title><link>https://example.com/2</link></item>
</channel></rss>"""


def test_strict_parse_alone_stops_at_the_break():
    from syndikit.tree import build

    tree = build(RAW_AMPERSAND)
    assert any(d.code == "xml.not-well-formed" for d in tree.diagnostics)


def test_recovery_reads_the_whole_feed():
    result = syndikit.parse(RAW_AMPERSAND)
    assert result.version == "rss20"
    assert [e.title for e in result.entries] == ["a & b", "c"]
    codes = {d.code for d in result.diagnostics}
    assert {"xml.not-well-formed", "xml.recovered"} <= codes


def test_recovery_still_reports_the_problem():
    """A recovered feed is not a clean feed: bozo-equivalent state is preserved."""
    result = syndikit.parse(RAW_AMPERSAND)
    assert not result.ok
    assert any(d.severity == "error" for d in result.diagnostics)


def test_mismatched_tags_recover():
    result = syndikit.parse(MISMATCHED)
    assert [e.title for e in result.entries] == ["one", "two"]


def test_html_is_not_recovered_into_a_feed():
    result = syndikit.parse("<html><body><p>not a feed</p></body></html>")
    assert result.version == ""
    assert result.entries == ()


def test_loose_parser_resolves_namespace_prefixes():
    tree = build_loose(
        '<rss xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<channel><item><dc:date>2026-08-25</dc:date></item></channel></rss>"
    )
    item = tree.root.find("channel/item")
    assert item.text_of("{http://purl.org/dc/elements/1.1/}date") == "2026-08-25"


@pytest.mark.parametrize(
    "text",
    ["", "<", "<rss", "<rss><channel><item>", "&&&", "<?xml version='1.0'?>"],
)
def test_broken_input_never_raises(text):
    assert isinstance(syndikit.parse(text), syndikit.Result)
