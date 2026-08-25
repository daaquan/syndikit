"""RSS 0.9x / 2.0 and RSS 1.0 (RDF).

The two share almost all of their field meanings and differ in where the items
live, so the item mapping is written once and handed the namespace to use.
"""

from __future__ import annotations

from dataclasses import replace

from ..dates import parse_date
from ..model import Content, Entry, Feed, Person, Result
from ..tree import Node
from . import (
    CONTENT,
    DC,
    RSS10,
    content_of,
    enclosures_of,
    first_text,
    links_of,
    person_from_rss,
)

__all__ = ["parse_rdf", "parse_rss"]


def _html(content: Content | None) -> Content | None:
    """Mark RSS prose as HTML unless it already declared its own type."""
    if content is None or content.type != "text":
        return content
    return replace(content, type="html")


def _people(node: Node, core: str) -> tuple[Person, ...]:
    people = [person_from_rss(n.all_text()) for n in node.findall(f"{core}author") if n.all_text()]
    people += [Person(name=n.all_text().strip()) for n in node.findall(f"{{{DC}}}creator")]
    return tuple(p for p in people if str(p))


def _categories(node: Node, core: str) -> tuple[str, ...]:
    names = [n.all_text().strip() for n in node.findall(f"{core}category")]
    names += [n.all_text().strip() for n in node.findall(f"{{{DC}}}subject")]
    return tuple(dict.fromkeys(name for name in names if name))


def _entry(item: Node, core: str, language: str | None) -> Entry:
    guid = item.find(f"{core}guid")
    link = first_text(item, f"{core}link")
    if link is None and guid is not None and guid.attribute("isPermaLink") != "false":
        candidate = guid.all_text().strip()
        link = candidate if candidate.startswith(("http://", "https://")) else None

    published = parse_date(
        first_text(item, f"{core}pubDate", f"{{{DC}}}date", f"{core}date")
    )
    updated = parse_date(first_text(item, f"{{{DC}}}modified", "{http://www.w3.org/2005/Atom}updated"))

    return Entry(
        id=first_text(item, f"{core}guid", f"{{{DC}}}identifier") or link,
        title=first_text(item, f"{core}title"),
        link=link,
        links=links_of(item.findall(f"{core}link") + item.findall("{http://www.w3.org/2005/Atom}link")),
        # RSS says description may carry HTML-encoded markup, and in practice it
        # almost always does, so it is typed as html rather than text.
        summary=_html(
            content_of(item, f"{core}description", f"{{{DC}}}description", language=language)
        ),
        contents=tuple(
            c
            for c in (_html(content_of(item, f"{{{CONTENT}}}encoded", language=language)),)
            if c is not None
        ),
        authors=_people(item, core),
        categories=_categories(item, core),
        published=published,
        updated=updated or published,
        enclosures=enclosures_of(item.findall(f"{core}enclosure")),
        language=language,
        node=item,
    )


def _feed(channel: Node, core: str, language: str | None) -> Feed:
    return Feed(
        title=first_text(channel, f"{core}title"),
        subtitle=_html(content_of(channel, f"{core}description", language=language)),
        link=first_text(channel, f"{core}link"),
        links=links_of(
            channel.findall(f"{core}link") + channel.findall("{http://www.w3.org/2005/Atom}link")
        ),
        language=language,
        updated=parse_date(
            first_text(channel, f"{core}lastBuildDate", f"{{{DC}}}date", f"{core}pubDate")
        ),
        published=parse_date(first_text(channel, f"{core}pubDate")),
        authors=_people(channel, core)
        or tuple(
            person_from_rss(text)
            for text in filter(None, [first_text(channel, f"{core}managingEditor")])
        ),
        categories=_categories(channel, core),
        generator=first_text(channel, f"{core}generator"),
        icon=first_text(channel, f"{core}image/{core}url", f"{core}image"),
        rights=first_text(channel, f"{core}copyright", f"{{{DC}}}rights"),
        node=channel,
    )


def parse_rss(root: Node, version: str) -> Result:
    """RSS 0.9x and 2.0: ``<rss><channel>`` with ``<item>`` inside the channel."""
    channel = root.find("{}channel") or root.find("channel") or root
    language = first_text(channel, "{}language", f"{{{DC}}}language")
    items = channel.findall("{}item") or root.findall("{}item")
    return Result(
        version=version,
        feed=_feed(channel, "{}", language),
        entries=tuple(_entry(item, "{}", language) for item in items),
    )


def parse_rdf(root: Node) -> Result:
    """RSS 1.0: an RDF document whose ``item`` elements are siblings of ``channel``."""
    core = f"{{{RSS10}}}"
    channel = root.find(f"{core}channel") or root
    language = first_text(channel, f"{{{DC}}}language", f"{core}language")
    items = root.findall(f"{core}item") or channel.findall(f"{core}item")
    return Result(
        version="rss10",
        feed=_feed(channel, core, language),
        entries=tuple(_entry(item, core, language) for item in items),
    )
