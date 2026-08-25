"""L3 tests: what each dialect means, and the cases feeds get wrong."""

import json
from datetime import datetime, timezone

import syndikit

RSS20 = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"
     xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>Channel</title>
    <link>https://example.com/</link>
    <description>About</description>
    <language>ja</language>
    <atom:link href="https://example.com/feed" rel="self"/>
    <item>
      <title>First</title>
      <link>https://example.com/1</link>
      <guid isPermaLink="false">tag:example.com,2026:1</guid>
      <pubDate>Mon, 24 Aug 2026 10:00:00 +0900</pubDate>
      <description>&lt;p&gt;summary&lt;/p&gt;</description>
      <content:encoded><![CDATA[<p>the whole post</p>]]></content:encoded>
      <author>writer@example.com (A Writer)</author>
      <dc:creator>Another Writer</dc:creator>
      <category>alpha</category>
      <category>beta</category>
      <enclosure url="https://example.com/a.mp3" type="audio/mpeg" length="1234"/>
    </item>
  </channel>
</rss>"""

RSS10 = """<?xml version="1.0" encoding="utf-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel rdf:about="https://example.com/">
    <title>RDF channel</title>
    <link>https://example.com/</link>
  </channel>
  <item rdf:about="https://example.com/1">
    <title>RDF item</title>
    <link>https://example.com/1</link>
    <dc:date>2026-08-24T10:00:00+09:00</dc:date>
    <dc:subject>one</dc:subject>
    <dc:subject>two</dc:subject>
    <dc:creator>Writer</dc:creator>
  </item>
</rdf:RDF>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="en">
  <title>Atom feed</title>
  <link rel="self" href="https://example.com/feed"/>
  <link rel="alternate" href="https://example.com/"/>
  <updated>2026-08-24T01:00:00Z</updated>
  <author><name>Feed Author</name><email>a@example.com</email></author>
  <entry>
    <title>Atom entry</title>
    <id>urn:uuid:1</id>
    <link rel="alternate" href="https://example.com/1"/>
    <link rel="enclosure" href="https://example.com/a.mp3" type="audio/mpeg" length="9"/>
    <published>2026-08-23T01:00:00Z</published>
    <updated>2026-08-24T02:00:00Z</updated>
    <category term="alpha"/>
    <category term="beta"/>
    <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">a <b>bold</b> post</div>
    </content>
  </entry>
</feed>"""


def test_rss20_maps_every_field():
    result = syndikit.parse(RSS20)
    entry = result.entries[0]
    assert result.version == "rss20"
    assert result.feed.title == "Channel"
    assert result.feed.language == "ja"
    assert entry.id == "tag:example.com,2026:1"
    assert entry.link == "https://example.com/1"
    assert entry.published == datetime(2026, 8, 24, 1, 0, tzinfo=timezone.utc)
    assert entry.summary.value == "<p>summary</p>"
    assert entry.content.value == "<p>the whole post</p>"
    assert entry.enclosures[0].length == 1234
    assert entry.language == "ja"


def test_rss20_keeps_every_category_and_author():
    """feedparser's flat dict keeps one category and one author; both are wrong."""
    entry = syndikit.parse(RSS20).entries[0]
    assert entry.categories == ("alpha", "beta")
    assert [str(p) for p in entry.authors] == ["A Writer <writer@example.com>", "Another Writer"]


def test_rss10_items_are_siblings_of_channel():
    result = syndikit.parse(RSS10)
    assert result.version == "rss10"
    assert result.feed.title == "RDF channel"
    assert len(result.entries) == 1
    assert result.entries[0].categories == ("one", "two")
    assert result.entries[0].published == datetime(2026, 8, 24, 1, 0, tzinfo=timezone.utc)


def test_atom_links_summary_and_xhtml_content():
    result = syndikit.parse(ATOM)
    entry = result.entries[0]
    assert result.version == "atom10"
    assert result.feed.link == "https://example.com/"
    assert str(result.feed.author) == "Feed Author <a@example.com>"
    assert entry.link == "https://example.com/1"
    assert entry.categories == ("alpha", "beta")
    assert entry.content.type == "xhtml"
    expected = '<div xmlns="http://www.w3.org/1999/xhtml">a <b>bold</b> post</div>'
    assert entry.content.value == expected
    assert entry.enclosures[0].href == "https://example.com/a.mp3"
    assert entry.updated > entry.published


def test_json_feed():
    raw = json.dumps(
        {
            "version": "https://jsonfeed.org/version/1.1",
            "title": "JSON",
            "home_page_url": "https://example.com/",
            "items": [
                {
                    "id": "1",
                    "url": "https://example.com/1",
                    "title": "Item",
                    "content_html": "<p>hi</p>",
                    "date_published": "2026-08-24T01:00:00Z",
                    "tags": ["alpha", "beta"],
                }
            ],
        }
    )
    result = syndikit.parse(raw)
    assert result.version == "json11"
    assert result.feed.title == "JSON"
    assert result.entries[0].content.value == "<p>hi</p>"
    assert result.entries[0].categories == ("alpha", "beta")


def test_entries_keep_a_reference_to_the_tree():
    entry = syndikit.parse(RSS20).entries[0]
    assert entry.node is not None
    assert entry.node.text_of("title") == "First"


def test_unknown_root_is_reported_not_guessed():
    result = syndikit.parse("<html><body>not a feed</body></html>")
    assert result.version == ""
    assert [d.code for d in result.diagnostics] == ["feed.unrecognised"]


def test_line_numbers_survive_prolog_removal():
    result = syndikit.parse("\n\n<?xml version='1.0'?>\n<rss><channel><item></rss>")
    broken = [d for d in result.diagnostics if d.code == "xml.not-well-formed"]
    assert broken and broken[0].line == 4
