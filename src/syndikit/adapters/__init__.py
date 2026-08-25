"""L3 adapters: one module per feed dialect, plus the shared vocabulary.

An adapter answers two questions: "is this my dialect?" and "what does this
tree mean?".  Detection looks at the root element rather than guessing from the
URL or the media type, both of which publishers get wrong constantly.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ..model import Content, Enclosure, Link, Person, Result
from ..tree import Node

ATOM10 = "http://www.w3.org/2005/Atom"
ATOM03 = "http://purl.org/atom/ns#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RSS10 = "http://purl.org/rss/1.0/"
RSS09 = "http://my.netscape.com/rdf/simple/0.9/"
DC = "http://purl.org/dc/elements/1.1/"
CONTENT = "http://purl.org/rss/1.0/modules/content/"
MEDIA = "http://search.yahoo.com/mrss/"
ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"

__all__ = ["Result", "detect", "first_text", "parse_tree"]


def first_text(node: Node | None, *paths: str) -> str | None:
    """First non-empty text among ``paths``, tried in order.

    Order matters: a bare ``{}title`` is checked before a namespace-agnostic
    ``title`` so that an Atom element embedded in RSS cannot shadow the RSS one.
    """
    if node is None:
        return None
    for path in paths:
        for found in node.findall(path):
            text = found.all_text().strip()
            if text:
                return text
    return None


def content_of(node: Node | None, *paths: str, language: str | None = None) -> Content | None:
    """Build a :class:`Content`, honouring Atom's ``type`` attribute."""
    if node is None:
        return None
    for path in paths:
        for found in node.findall(path):
            kind = found.attribute("type") or "text"
            value = found.inner_xml().strip() if kind == "xhtml" else found.all_text().strip()
            if value:
                return Content(
                    value=value,
                    type=kind,
                    language=found.attribute("{http://www.w3.org/XML/1998/namespace}lang")
                    or language,
                    base=found.attribute("{http://www.w3.org/XML/1998/namespace}base"),
                )
    return None


def links_of(nodes: Iterable[Node]) -> tuple[Link, ...]:
    links: list[Link] = []
    for node in nodes:
        href = (node.attribute("href") or node.all_text()).strip()
        if not href:
            continue
        links.append(
            Link(
                href=href,
                rel=node.attribute("rel") or "alternate",
                type=node.attribute("type"),
                title=node.attribute("title"),
                length=_int(node.attribute("length")),
            )
        )
    return tuple(links)


def enclosures_of(nodes: Iterable[Node]) -> tuple[Enclosure, ...]:
    found: list[Enclosure] = []
    for node in nodes:
        href = (node.attribute("url") or node.attribute("href") or "").strip()
        if href:
            found.append(
                Enclosure(
                    href=href,
                    type=node.attribute("type"),
                    length=_int(node.attribute("length")),
                )
            )
    return tuple(found)


def person_from_rss(raw: str) -> Person:
    """RSS says ``author`` is ``email (Name)``; plenty of feeds say otherwise."""
    text = raw.strip()
    if text.endswith(")") and "(" in text:
        email, _, name = text.partition("(")
        return Person(name=name.rstrip(")").strip() or None, email=email.strip() or None)
    if "@" in text and " " not in text:
        return Person(email=text)
    return Person(name=text)


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


Adapter = Callable[[Node], Result]


def detect(root: Node) -> str:
    """Name the dialect of ``root``, or ``""`` if it is not a feed."""
    if root.namespace == ATOM10 and root.local == "feed":
        return "atom10"
    if root.namespace == ATOM03 and root.local == "feed":
        return "atom03"
    if root.namespace == RDF and root.local == "RDF":
        return "rss10"
    if root.local == "rss" and root.namespace in (None, ""):
        version = root.attribute("version") or "2.0"
        return "rss20" if version.startswith(("2", "0.9")) else f"rss{version}"
    if root.local == "feed":  # namespace-less Atom happens
        return "atom10"
    if root.local == "channel" and root.namespace == RSS10:
        return "rss10"
    return ""


def parse_tree(root: Node) -> Result:
    """Dispatch a tree to the adapter that claims it."""
    from . import atom, rss  # imported here to keep the dialects independent

    version = detect(root)
    if version.startswith("atom"):
        return atom.parse(root, version)
    if version == "rss10":
        return rss.parse_rdf(root)
    if version.startswith("rss"):
        return rss.parse_rss(root, version)
    return Result(version="")
