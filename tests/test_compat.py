"""L4 tests: the shim's own behaviour, and parity with feedparser itself.

The parity test is the acceptance criterion for migrating an existing codebase:
change the import, keep the code.  Known, deliberate divergences are listed in
``docs/feedparser-differences.md`` and asserted here so they cannot drift.
"""

import pickle
import time

import pytest
from corpus_support import fixtures

from syndikit.compat import feedparser as shim

upstream = pytest.importorskip("feedparser")

RSS = """<rss version="2.0"><channel>
  <title>Channel</title><link>https://example.com/</link><description>d</description>
  <item>
    <title>Item</title><link>https://example.com/1</link>
    <description>&lt;p&gt;body&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;</description>
    <pubDate>Mon, 24 Aug 2026 10:00:00 +0900</pubDate>
    <category>a</category><category>b</category>
  </item>
</channel></rss>"""


def test_attribute_and_key_access_agree():
    feed = shim.parse(RSS)
    assert feed.entries[0].title == feed["entries"][0]["title"] == "Item"
    assert feed.feed.title == "Channel"
    assert feed.version == "rss20"
    assert feed.bozo is False


def test_feedparser_aliases_resolve():
    entry = shim.parse(RSS).entries[0]
    assert entry.get("description") == entry.get("summary")
    assert "description" in entry
    assert entry.get("missing", "fallback") == "fallback"


def test_time_structs_are_utc():
    entry = shim.parse(RSS).entries[0]
    assert isinstance(entry.published_parsed, time.struct_time)
    assert entry.published_parsed.tm_hour == 1  # 10:00 +0900


def test_summary_is_sanitized_by_default():
    assert shim.parse(RSS).entries[0].summary == "<p>body</p>"
    raw = shim.parse(RSS, sanitize_html=False).entries[0].summary
    assert "<script>" in raw


def test_tags_keep_every_category():
    assert [t["term"] for t in shim.parse(RSS).entries[0].tags] == ["a", "b"]


def test_full_data_is_reachable_from_the_flat_view():
    entry = shim.parse(RSS).entries[0]
    assert entry.syndikit.categories == ("a", "b")


def test_bozo_exception_is_picklable():
    """feedparser stores a live SAXParseException here, which cannot be pickled."""
    feed = shim.parse("<rss><channel><item></rss>")
    assert feed.bozo is True
    restored = pickle.loads(pickle.dumps(feed))
    assert restored["bozo_exception"].diagnostics


@pytest.mark.parametrize("fixture", fixtures(), ids=str)
def test_parity_with_feedparser(fixture):
    """Same version, same entry count, same titles and links, on real feeds."""
    theirs = upstream.parse(fixture.body)
    ours = shim.parse(fixture.body)

    assert ours.version == theirs.version
    assert len(ours.entries) == len(theirs.entries)
    assert ours.feed.get("title") == (theirs.feed.get("title") or "")

    for mine, theirs_entry in zip(ours.entries, theirs.entries, strict=True):
        assert mine.get("title") == theirs_entry.get("title")
        assert mine.get("link") == theirs_entry.get("link")
        assert mine.get("published_parsed") == theirs_entry.get("published_parsed") or (
            # syndikit reads dc:date where feedparser gives up; never the reverse.
            theirs_entry.get("published_parsed") is None
        )
        if theirs_entry.get("id") is not None:
            assert mine.get("id") == theirs_entry.get("id")
