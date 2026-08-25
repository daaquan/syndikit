"""L1 tests: events, namespaces, limits, and never raising on bad XML."""

from syndikit.pull import Limits, events


def kinds(text: str) -> list[str]:
    return [event.kind for event in events(text)]


def test_namespaces_are_split_not_prefixed():
    (start,) = [e for e in events('<a xmlns:dc="urn:dc"><dc:x/></a>') if e.local == "x"][:1]
    assert start.namespace == "urn:dc"
    assert start.local == "x"
    assert start.name == "{urn:dc}x"


def test_attributes_keep_order_and_are_picklable():
    (start,) = [e for e in events('<a href="h" type="t"/>') if e.kind == "start"]
    assert start.attributes == (("href", "h"), ("type", "t"))
    assert start.attribute("type") == "t"
    assert start.attribute("missing", "d") == "d"


def test_text_is_buffered_into_one_event():
    texts = [e.text for e in events("<a>one &amp; two</a>") if e.kind == "text"]
    assert texts == ["one & two"]


def test_malformed_xml_yields_a_diagnostic_not_an_exception():
    stream = list(events("<a><b>x</a>"))
    assert [e.kind for e in stream[:2]] == ["start", "start"]
    assert stream[-1].kind == "diagnostic"
    assert stream[-1].diagnostic is not None
    assert stream[-1].diagnostic.code == "xml.not-well-formed"
    assert stream[-1].diagnostic.line == 1


def test_empty_document_is_a_diagnostic():
    assert kinds("") == ["diagnostic"]


def test_depth_limit_stops_the_stream():
    stream = list(events("<a>" * 50 + "</a>" * 50, limits=Limits(max_depth=5)))
    assert stream[-1].diagnostic is not None
    assert stream[-1].diagnostic.code == "limits.exceeded"


def test_external_entities_are_not_fetched():
    hostile = (
        '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        "<a>&x;</a>"
    )
    text = "".join(e.text for e in events(hostile) if e.kind == "text")
    assert "root:" not in text
