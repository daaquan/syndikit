"""L2 tests, centred on the repeated-element cluster feedparser cannot express."""

import pickle

from syndikit.tree import build

REPEATS = """<?xml version="1.0"?>
<rss xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel>
    <item>
      <category>one</category>
      <category>two</category>
      <category>three</category>
      <dc:subject>alpha</dc:subject>
      <dc:subject>beta</dc:subject>
    </item>
  </channel>
</rss>"""


def test_repeated_siblings_all_survive():
    """feedparser #139/#145/#190/#317/#409: a flat dict keeps only one of these."""
    item = build(REPEATS).root.find("channel/item")
    assert [n.text for n in item.findall("category")] == ["one", "two", "three"]
    assert [n.text for n in item.findall("dc:subject")] == []  # prefixes are not names
    assert [n.text for n in item.findall("subject")] == ["alpha", "beta"]


def test_namespace_matching_is_explicit_or_relaxed():
    item = build(REPEATS).root.find("channel/item")
    dc = "{http://purl.org/dc/elements/1.1/}subject"
    assert len(item.findall(dc)) == 2
    assert item.findall("{}subject") == ()
    assert item.findall("{}category") != ()


def test_nodes_know_their_position():
    item = build(REPEATS).root.find("channel/item")
    assert item.find("category").line == 5


def test_all_text_walks_descendants():
    tree = build("<a>x<b>y</b>z</a>")
    assert tree.root.text == "x"
    assert tree.root.find("b").tail == "z"
    assert tree.root.all_text() == "xyz"


def test_truncated_document_keeps_what_parsed():
    tree = build("<a><b>kept</b><c>")
    assert tree.root is not None
    assert tree.root.text_of("b") == "kept"
    assert [d.code for d in tree.diagnostics] == ["xml.not-well-formed"]


def test_tree_is_picklable():
    tree = build(REPEATS)
    assert pickle.loads(pickle.dumps(tree)) == tree
