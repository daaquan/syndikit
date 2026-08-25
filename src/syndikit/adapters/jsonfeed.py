"""JSON Feed 1.0 / 1.1 (https://jsonfeed.org/version/1.1).

No XML is involved, so this adapter starts from parsed JSON rather than a tree.
Entries therefore have no ``node``; the raw ``dict`` is the escape hatch.
"""

from __future__ import annotations

from typing import Any

from ..dates import parse_date
from ..model import Content, Enclosure, Entry, Feed, Link, Person, Result

__all__ = ["is_json_feed", "parse"]


def is_json_feed(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    version = data.get("version")
    return isinstance(version, str) and "jsonfeed" in version


def _people(raw: Any) -> tuple[Person, ...]:
    entries = raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else []
    return tuple(
        Person(name=e.get("name"), uri=e.get("url"))
        for e in entries
        if isinstance(e, dict) and (e.get("name") or e.get("url"))
    )


def _attachments(raw: Any) -> tuple[Enclosure, ...]:
    items = raw if isinstance(raw, list) else []
    return tuple(
        Enclosure(
            href=a["url"],
            type=a.get("mime_type"),
            length=a.get("size_in_bytes") if isinstance(a.get("size_in_bytes"), int) else None,
        )
        for a in items
        if isinstance(a, dict) and isinstance(a.get("url"), str)
    )


def _entry(raw: dict[str, Any], language: str | None) -> Entry:
    html, text = raw.get("content_html"), raw.get("content_text")
    contents = []
    if isinstance(html, str) and html:
        contents.append(Content(value=html, type="html", language=language))
    if isinstance(text, str) and text:
        contents.append(Content(value=text, type="text", language=language))
    summary = raw.get("summary")
    return Entry(
        id=str(raw["id"]) if raw.get("id") is not None else None,
        title=raw.get("title"),
        link=raw.get("url"),
        links=tuple(
            Link(href=raw[key], rel=rel)
            for key, rel in (("url", "alternate"), ("external_url", "related"))
            if isinstance(raw.get(key), str)
        ),
        summary=Content(value=summary, language=language) if isinstance(summary, str) else None,
        contents=tuple(contents),
        authors=_people(raw.get("authors") or raw.get("author")),
        categories=tuple(t for t in raw.get("tags", []) if isinstance(t, str)),
        published=parse_date(raw.get("date_published")),
        updated=parse_date(raw.get("date_modified")) or parse_date(raw.get("date_published")),
        enclosures=_attachments(raw.get("attachments")),
        language=raw.get("language") or language,
    )


def parse(data: dict[str, Any]) -> Result:
    language = data.get("language") if isinstance(data.get("language"), str) else None
    version = "json11" if data.get("version", "").endswith("1.1") else "json1"
    feed = Feed(
        title=data.get("title"),
        subtitle=Content(value=data["description"], language=language)
        if isinstance(data.get("description"), str)
        else None,
        link=data.get("home_page_url"),
        links=tuple(
            Link(href=data[key], rel=rel)
            for key, rel in (("home_page_url", "alternate"), ("feed_url", "self"))
            if isinstance(data.get(key), str)
        ),
        language=language,
        authors=_people(data.get("authors") or data.get("author")),
        icon=data.get("icon") or data.get("favicon"),
    )
    raw_items = data.get("items")
    items: list[Any] = raw_items if isinstance(raw_items, list) else []
    entries = tuple(_entry(i, language) for i in items if isinstance(i, dict))
    return Result(version=version, feed=feed, entries=entries)
