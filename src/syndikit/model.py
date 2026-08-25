"""L3: the typed view of a feed.

Everything here is frozen, holds only builtin types plus other model objects,
and keeps a reference back to the L2 :class:`~syndikit.tree.Node` it came from.
That back-reference is the escape hatch: the model is a *projection*, never the
only copy of the data, so a field this library does not model is still one
attribute away.

Repeated things are tuples, not overwritten scalars.  That is the whole point.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .diagnostics import Diagnostic
from .tree import Node

__all__ = ["Content", "Enclosure", "Entry", "Feed", "Link", "Person", "Result"]


@dataclass(frozen=True, slots=True)
class Link:
    href: str
    rel: str = "alternate"
    type: str | None = None
    title: str | None = None
    length: int | None = None


@dataclass(frozen=True, slots=True)
class Person:
    name: str | None = None
    email: str | None = None
    uri: str | None = None

    def __str__(self) -> str:
        if self.name and self.email:
            return f"{self.name} <{self.email}>"
        return self.name or self.email or self.uri or ""


@dataclass(frozen=True, slots=True)
class Enclosure:
    href: str
    type: str | None = None
    length: int | None = None


@dataclass(frozen=True, slots=True)
class Content:
    """A body of text plus how it should be interpreted."""

    value: str
    type: str = "text"
    language: str | None = None
    base: str | None = None

    @property
    def is_html(self) -> bool:
        return self.type in {"html", "xhtml", "text/html", "application/xhtml+xml"}


@dataclass(frozen=True, slots=True)
class Entry:
    """One item or entry."""

    id: str | None = None
    title: str | None = None
    link: str | None = None
    links: tuple[Link, ...] = ()
    summary: Content | None = None
    contents: tuple[Content, ...] = ()
    authors: tuple[Person, ...] = ()
    contributors: tuple[Person, ...] = ()
    categories: tuple[str, ...] = ()
    published: datetime | None = None
    updated: datetime | None = None
    enclosures: tuple[Enclosure, ...] = ()
    language: str | None = None
    node: Node | None = field(default=None, repr=False)

    @property
    def author(self) -> Person | None:
        return self.authors[0] if self.authors else None

    @property
    def content(self) -> Content | None:
        """The richest body available: full content, else the summary."""
        return self.contents[0] if self.contents else self.summary


@dataclass(frozen=True, slots=True)
class Feed:
    """Channel-level metadata."""

    title: str | None = None
    subtitle: Content | None = None
    link: str | None = None
    links: tuple[Link, ...] = ()
    language: str | None = None
    updated: datetime | None = None
    published: datetime | None = None
    authors: tuple[Person, ...] = ()
    categories: tuple[str, ...] = ()
    generator: str | None = None
    icon: str | None = None
    rights: str | None = None
    node: Node | None = field(default=None, repr=False)

    @property
    def author(self) -> Person | None:
        return self.authors[0] if self.authors else None


@dataclass(frozen=True, slots=True)
class Result:
    """What :func:`syndikit.parse` returns.

    ``diagnostics`` collects everything noticed at every layer.  Parsing does
    not raise unless ``strict=True``, because a feed that is 95% readable is
    worth 95% of the data.
    """

    version: str = ""
    feed: Feed = field(default_factory=Feed)
    entries: tuple[Entry, ...] = ()
    encoding: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def ok(self) -> bool:
        return bool(self.version) and not any(d.severity == "error" for d in self.diagnostics)

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self.entries)
