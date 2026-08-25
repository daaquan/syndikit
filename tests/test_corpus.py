"""Conformance against 32 real feeds, frozen once and read offline.

These are the feeds the project actually consumes: Japanese and English news,
Hatena RDF, Google News, Reddit Atom, FeedBurner, Zenn, ITmedia.  If syndikit
regresses on real-world markup, it fails here first.
"""

import pickle

import pytest

import syndikit
from corpus_support import fixtures

# Fetched with status 200 but served an HTML page instead of a feed.  Kept in
# the corpus on purpose: "the publisher broke it" must degrade, not explode.
NOT_A_FEED = {"https://www.japantimes.co.jp/news/business/feed/"}

FEEDS = [f for f in fixtures() if f.url not in NOT_A_FEED]


@pytest.mark.parametrize("fixture", FEEDS, ids=str)
def test_real_feed_parses(fixture):
    result = syndikit.parse(fixture.body, http_charset=fixture.http_charset)
    assert result.version, f"{fixture.url} was not recognised as a feed"
    assert result.feed.title
    assert result.entries


@pytest.mark.parametrize("fixture", FEEDS, ids=str)
def test_every_entry_has_the_basics(fixture):
    result = syndikit.parse(fixture.body, http_charset=fixture.http_charset)
    for entry in result.entries:
        assert entry.id
        assert entry.link
        assert entry.title is not None
        assert entry.published is not None
        assert entry.published.tzinfo is not None


@pytest.mark.parametrize("fixture", fixtures(status=None), ids=str)
def test_nothing_in_the_corpus_raises(fixture):
    """Including the 404 HTML pages: a dead feed URL must not crash a collector."""
    result = syndikit.parse(fixture.body, http_charset=fixture.http_charset)
    assert isinstance(result, syndikit.Result)


@pytest.mark.parametrize("fixture", FEEDS[:5], ids=str)
def test_results_are_picklable(fixture):
    result = syndikit.parse(fixture.body, http_charset=fixture.http_charset)
    assert len(pickle.loads(pickle.dumps(result)).entries) == len(result.entries)


def test_html_served_as_a_feed_degrades_quietly():
    (fixture,) = [f for f in fixtures() if f.url in NOT_A_FEED]
    result = syndikit.parse(fixture.body)
    assert result.version == ""
    assert result.entries == ()
    assert any(d.severity == "error" for d in result.diagnostics)
