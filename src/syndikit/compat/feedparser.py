"""L4: a feedparser-shaped view of a syndikit result.

Change the import, keep the code:

    from syndikit.compat import feedparser
    feed = feedparser.parse(url)

What matches feedparser: attribute-and-key access, ``bozo``, ``entries``,
``feed``, ``version``, ``encoding``, the ``*_parsed`` ``struct_time`` fields,
and the key aliases (``description`` for ``summary``, ``guid`` for ``id``).

What deliberately differs:

* ``bozo_exception`` is a :class:`~syndikit.diagnostics.SyndikitError`, so the
  result stays picklable (feedparser stores a live ``SAXParseException``, which
  is kurtmckee/feedparser#511 defect 2).
* Scalar keys keep feedparser's one-value shape, but nothing is lost: every
  entry carries ``.syndikit`` with all repeats intact.
* ``parse()`` fetches only when given something that looks like a URL, and it
  does so through :mod:`syndikit.http`.
* ``id`` falls back to the entry link when a feed ships no ``guid``, where
  feedparser leaves it unset.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from .. import parse as _parse
from ..diagnostics import SyndikitError
from ..http import USER_AGENT, fetch
from ..model import Content, Entry, Feed, Person, Result
from ..sanitize import clean

__all__ = ["FeedParserDict", "parse"]

# feedparser exposes namespaced elements as flat ``prefix_localname`` keys, and
# real code reads them (``entry.hatena_bookmarkcount``, ``entry.dc_creator``).
# The shim resolves those keys from the tree on demand instead of storing a flat
# dict, so the convenience is available without the overwriting it causes.
PREFIX_NAMESPACES: dict[str, tuple[str, ...]] = {
    "atom": ("http://www.w3.org/2005/Atom", "http://purl.org/atom/ns#"),
    "cc": ("http://web.resource.org/cc/", "http://creativecommons.org/ns#"),
    "content": ("http://purl.org/rss/1.0/modules/content/",),
    "dc": ("http://purl.org/dc/elements/1.1/", "http://purl.org/dc/terms/"),
    "dcterms": ("http://purl.org/dc/terms/",),
    "feedburner": ("http://rssnamespace.org/feedburner/ext/1.0",),
    "geo": ("http://www.w3.org/2003/01/geo/wgs84_pos#",),
    "georss": ("http://www.georss.org/georss",),
    "hatena": ("http://www.hatena.ne.jp/info/xmlns#",),
    "itunes": ("http://www.itunes.com/dtds/podcast-1.0.dtd",),
    "media": ("http://search.yahoo.com/mrss/", "http://search.yahoo.com/mrss"),
    "prism": ("http://prismstandard.org/namespaces/1.2/basic/",),
    "slash": ("http://purl.org/rss/1.0/modules/slash/",),
    "sy": ("http://purl.org/rss/1.0/modules/syndication/",),
    "taxo": ("http://purl.org/rss/1.0/modules/taxonomy/",),
    "thr": ("http://purl.org/syndication/thread/1.0",),
    "wfw": ("http://wellformedweb.org/CommentAPI/",),
}

# feedparser lets several names reach the same value; code in the wild uses all
# of them, so the shim has to as well.
_ALIASES: dict[str, str] = {
    "description": "summary",
    "guid": "id",
    "modified": "updated",
    "modified_parsed": "updated_parsed",
    "date": "published",
    "date_parsed": "published_parsed",
    "issued": "published",
    "issued_parsed": "published_parsed",
    "channel": "feed",
    "items": "entries",
    "url": "href",
    "tagline": "subtitle",
    "copyright": "rights",
}


class FeedParserDict(dict):  # type: ignore[type-arg]
    """A dict whose keys are also attributes, with feedparser's aliases."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None

    def _from_tree(self, key: str) -> Any:
        """Resolve a ``prefix_localname`` key against the parsed element."""
        source = dict.get(self, "syndikit")
        node = getattr(source, "node", None)
        if node is None or "_" not in key:
            return None
        prefix, _, local = key.partition("_")
        namespaces = PREFIX_NAMESPACES.get(prefix)
        for child in node.children:
            if child.local != local:
                continue
            if namespaces is None or child.namespace in namespaces:
                return child.all_text().strip() or child.attribute("href") or ""
        return None

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value

    def __getitem__(self, key: str) -> Any:
        target = _ALIASES.get(key, key)
        if not dict.__contains__(self, target):
            if dict.__contains__(self, key):
                target = key
            else:
                found = self._from_tree(key)
                if found is not None:
                    return found
        return super().__getitem__(target)

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        if super().__contains__(_ALIASES.get(key, key)) or super().__contains__(key):
            return True
        return self._from_tree(key) is not None

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


def _struct(value: datetime | None) -> time.struct_time | None:
    return value.utctimetuple() if value is not None else None


def _detail(content: Content | None, *, sanitize: bool) -> FeedParserDict | None:
    if content is None:
        return None
    value = clean(content.value) if sanitize and content.is_html else content.value
    kind = content.type
    mime = kind if "/" in kind else {"html": "text/html", "xhtml": "application/xhtml+xml"}.get(
        kind, "text/plain"
    )
    return FeedParserDict(
        value=value,
        type=mime,
        language=content.language,
        base=content.base or "",
    )


def _person(person: Person | None) -> FeedParserDict | None:
    if person is None:
        return None
    detail = FeedParserDict()
    if person.name:
        detail["name"] = person.name
    if person.email:
        detail["email"] = person.email
    if person.uri:
        detail["href"] = person.uri
    return detail


def _links(entry: Entry | Feed) -> list[FeedParserDict]:
    links = [
        FeedParserDict(
            href=link.href,
            rel=link.rel,
            type=link.type or "",
            **({"title": link.title} if link.title else {}),
        )
        for link in entry.links
    ]
    for enclosure in getattr(entry, "enclosures", ()):
        links.append(
            FeedParserDict(
                href=enclosure.href,
                rel="enclosure",
                type=enclosure.type or "",
                length=str(enclosure.length or ""),
            )
        )
    return links


def _tags(names: tuple[str, ...]) -> list[FeedParserDict]:
    return [FeedParserDict(term=name, scheme=None, label=None) for name in names]


def _entry(entry: Entry, *, sanitize: bool) -> FeedParserDict:
    out = FeedParserDict(
        title=entry.title or "",
        title_detail=FeedParserDict(value=entry.title or "", type="text/plain"),
        links=_links(entry),
        tags=_tags(entry.categories),
        enclosures=[
            FeedParserDict(href=e.href, type=e.type or "", length=str(e.length or ""))
            for e in entry.enclosures
        ],
    )
    if entry.id:
        out["id"] = entry.id
    if entry.link:
        out["link"] = entry.link
    if entry.summary is not None:
        summary = _detail(entry.summary, sanitize=sanitize)
        out["summary"] = summary["value"] if summary else ""
        out["summary_detail"] = summary
    if entry.contents:
        out["content"] = [_detail(c, sanitize=sanitize) for c in entry.contents]
    if entry.published is not None:
        out["published"] = entry.published.isoformat()
        out["published_parsed"] = _struct(entry.published)
    if entry.updated is not None:
        out["updated"] = entry.updated.isoformat()
        out["updated_parsed"] = _struct(entry.updated)
    if entry.authors:
        out["author"] = str(entry.authors[0])
        out["author_detail"] = _person(entry.authors[0])
        out["authors"] = [_person(p) for p in entry.authors]
    # Everything the flat shape cannot hold stays one attribute away.
    out["syndikit"] = entry
    return out


def _feed(feed: Feed, *, sanitize: bool) -> FeedParserDict:
    out = FeedParserDict(
        title=feed.title or "",
        title_detail=FeedParserDict(value=feed.title or "", type="text/plain"),
        links=_links(feed),
        tags=_tags(feed.categories),
    )
    if feed.link:
        out["link"] = feed.link
    if feed.subtitle is not None:
        subtitle = _detail(feed.subtitle, sanitize=sanitize)
        out["subtitle"] = subtitle["value"] if subtitle else ""
        out["subtitle_detail"] = subtitle
    if feed.language:
        out["language"] = feed.language
    if feed.updated is not None:
        out["updated"] = feed.updated.isoformat()
        out["updated_parsed"] = _struct(feed.updated)
    if feed.published is not None:
        out["published"] = feed.published.isoformat()
        out["published_parsed"] = _struct(feed.published)
    if feed.generator:
        out["generator"] = feed.generator
    if feed.icon:
        out["image"] = FeedParserDict(href=feed.icon)
    if feed.rights:
        out["rights"] = feed.rights
    if feed.authors:
        out["author"] = str(feed.authors[0])
        out["author_detail"] = _person(feed.authors[0])
    out["syndikit"] = feed
    return out


def _is_url(value: object) -> bool:
    return isinstance(value, str) and value[:8].lower().startswith(("http://", "https://"))


def parse(
    url_file_stream_or_string: object,
    *,
    etag: str | None = None,
    modified: str | None = None,
    agent: str | None = None,
    request_headers: dict[str, str] | None = None,
    response_headers: dict[str, str] | None = None,
    resolve_relative_uris: bool | None = None,
    sanitize_html: bool | None = None,
) -> FeedParserDict:
    """Parse a feed from a URL, bytes, text, a path, or a file object."""
    source: object = url_file_stream_or_string
    http: Any = None
    charset: str | None = None

    if _is_url(source):
        http = fetch(
            str(source),
            etag=etag,
            last_modified=modified,
            headers=request_headers,
            user_agent=agent or USER_AGENT,
        )
        charset = http.charset
        source = http.body

    if response_headers and "content-type" in {k.lower() for k in response_headers}:
        for key, value in response_headers.items():
            if key.lower() == "content-type" and "charset=" in value:
                charset = value.split("charset=")[-1].split(";")[0].strip()

    result: Result = _parse(source, http_charset=charset)
    return _as_feedparser_dict(result, http, sanitize=sanitize_html is not False)


def _as_feedparser_dict(result: Result, http: Any, *, sanitize: bool = True) -> FeedParserDict:
    errors = tuple(d for d in result.diagnostics if d.severity == "error")
    out = FeedParserDict(
        bozo=bool(errors),
        entries=[_entry(entry, sanitize=sanitize) for entry in result.entries],
        feed=_feed(result.feed, sanitize=sanitize),
        version=result.version,
        encoding=result.encoding or "",
        namespaces={},
        syndikit=result,
    )
    if errors:
        # A picklable stand-in for feedparser's live SAXParseException.
        out["bozo_exception"] = SyndikitError(errors)
    if http is not None:
        out["status"] = http.status
        out["href"] = http.url
        out["headers"] = dict(http.headers)
        if http.etag:
            out["etag"] = http.etag
        if http.last_modified:
            out["modified"] = http.last_modified
    return out
