"""Atom 1.0 (RFC 4287) and the 0.3 draft that predates it."""

from __future__ import annotations

from ..dates import parse_date
from ..model import Entry, Feed, Link, Person, Result
from ..tree import Node
from . import content_of, enclosures_of, first_text, links_of

__all__ = ["parse"]

XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _people(node: Node, path: str) -> tuple[Person, ...]:
    people = []
    for person in node.findall(path):
        name = first_text(person, "name")
        email = first_text(person, "email")
        uri = first_text(person, "uri", "url", "homepage")
        if name or email or uri:
            people.append(Person(name=name, email=email, uri=uri))
    return tuple(people)


def _categories(node: Node) -> tuple[str, ...]:
    names = [
        (n.attribute("term") or n.attribute("label") or n.all_text()).strip()
        for n in node.findall("category")
    ]
    return tuple(dict.fromkeys(name for name in names if name))


def _alternate(links: tuple[Link, ...]) -> str | None:
    """The link a reader should follow: ``rel="alternate"``, else anything usable."""
    for link in links:
        if link.rel == "alternate":
            return link.href
    for link in links:
        if link.rel not in {"self", "enclosure", "edit", "replies", "hub"}:
            return link.href
    return None


def _entry(node: Node, language: str | None) -> Entry:
    links = links_of(node.findall("link"))
    language = node.attribute(XML_LANG) or language
    published = parse_date(first_text(node, "published", "issued", "created"))
    updated = parse_date(first_text(node, "updated", "modified"))
    return Entry(
        id=first_text(node, "id"),
        title=first_text(node, "title"),
        link=_alternate(links),
        links=links,
        summary=content_of(node, "summary", "tagline", language=language),
        contents=tuple(c for c in (content_of(node, "content", language=language),) if c),
        authors=_people(node, "author"),
        contributors=_people(node, "contributor"),
        categories=_categories(node),
        published=published or updated,
        updated=updated or published,
        enclosures=enclosures_of(
            n for n in node.findall("link") if n.attribute("rel") == "enclosure"
        ),
        language=language,
        node=node,
    )


def parse(root: Node, version: str) -> Result:
    language = root.attribute(XML_LANG)
    links = links_of(root.findall("link"))
    feed = Feed(
        title=first_text(root, "title"),
        subtitle=content_of(root, "subtitle", "tagline", language=language),
        link=_alternate(links),
        links=links,
        language=language,
        updated=parse_date(first_text(root, "updated", "modified")),
        authors=_people(root, "author"),
        categories=_categories(root),
        generator=first_text(root, "generator"),
        icon=first_text(root, "icon", "logo"),
        rights=first_text(root, "rights", "copyright"),
        node=root,
    )
    return Result(
        version=version,
        feed=feed,
        entries=tuple(_entry(entry, language) for entry in root.findall("entry")),
    )
